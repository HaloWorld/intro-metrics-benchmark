"""Apply the historical blind main-text gate before balancing the two cohorts."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gzip
import io
import json
import os
import re
import shutil
import struct
import zlib

from .bootstrap import historical
from .common import LOCAL, OUT, ROOT, anonymous_inputs, main_pool, order, read, rows, sha, wire, write
from .public_data import fetch
from ..archive_inputs import archive_selections
from ..data import bound_file, digest, guarded

WORK = OUT / "material-workspace"
TYPES = ("method", "theory", "empirical", "resource")
ARCHIVE = "https://huggingface.co/datasets/Daoze/ReviewRebuttal/resolve/0171bacee24a9d405792a32231dabcdb3788b365/papers.zip"


def classify(body):
    from scripts.reviewer_criteria.historical_pool.pool_splits import CONTRIB

    text = re.sub(r"\s+", " ", body)
    for kind, rule in CONTRIB.items():
        if match := re.search(rule, text, re.I):
            return kind, match.group()[:230]
    rules = (
        (
            "theory",
            r"\b(?:we|this work|this paper)\b[^.!?]{0,35}\b(?:demonstrate|give|show|prove|establish|derive)\b[^.!?]{0,90}\b(?:regret|upper bound|lower bound|converges|convergence rate|provably|minimax|sample complexity)\b",
        ),
        (
            "resource",
            r"\b(?:we|this work|this paper)\b[^.!?]{0,30}\b(?:release|collect|curate|introduce|construct)\b[^.!?]{0,65}\b(?:new dataset|new benchmark|new corpus|annotated dataset|testbed)\b",
        ),
        (
            "empirical",
            r"\b(?:we|this work|this paper)\b[^.!?]{0,40}\b(?:empirically|empirical study|systematically investigate|analyze the behavior|extensive analysis|experimental study|characterize the)\b[^.!?]{5,70}",
        ),
        (
            "method",
            r"\b(?:we|this work|this paper)\b[^.!?]{0,35}\b(?:propose|introduce|design|develop|present)\b[^.!?]{2,110}\b(?:network|method|algorithm|technique|loss|model|approach|procedure|strategy|module|system|estimator|mechanism)\b",
        ),
    )
    for kind, rule in rules:
        if match := re.search(rule, text, re.I):
            return kind, match.group()[:230]
    return "unclear", ""


def candidate_queue():
    historical()
    papers = anonymous_inputs()
    ledger = {}
    for k, p in papers.items():
        if not (
            main_pool(p)
            or p["carrier"] == "native_pdf"
            and (p["edition"] == "ICLR-2023" or p["gate"] == "cleared")
        ):
            continue
        if not p["t_clearance"]:
            ledger[k] = {"decision": "quarantine", "reason": "no_independent_T_exclusion"}
            continue
        if p["gate"] == "quarantined":
            ledger[k] = {"decision": "quarantine", "reason": "archived_maintext_failure"}
            continue
        if p["type"] == "unclear":
            src = p["source"].get("md")
            if p["carrier"] == "native_pdf":
                ledger[k] = {"decision": "candidate", "type_pending_verified_body": True}
                continue
            if not src:
                ledger[k] = {"decision": "quarantine", "reason": "no_type_evidence"}
                continue
            body = bound_file(LOCAL, src["cache_path"], src["sha256"]).read_text()
            body = re.split(r"(?im)^\s*#{0,3}\s*abstract\s*$", body, maxsplit=1)
            if len(body) != 2:
                ledger[k] = {"decision": "quarantine", "reason": "no_anonymous_abstract_boundary"}
                continue
            science = re.split(r"(?im)^\s*#{0,3}\s*(?:references|bibliography)\s*$", body[1])[0]
            p["type"], quote = classify(science)
            ledger[k] = {"type_from_blind_body": p["type"], "evidence": quote}
            if p["type"] == "unclear":
                ledger[k].update(decision="quarantine", reason="no_unambiguous_primary_contribution")
                continue
        ledger.setdefault(k, {})["decision"] = "candidate"
    candidates = [p for k, p in papers.items() if ledger.get(k, {}).get("decision") == "candidate"]
    groups = defaultdict(list)
    use = []
    for p in candidates:
        if (
            p["gate"] == "cleared"
            or p["tier"] in ("Oral", "Spotlight")
            or p["carrier"] == "native_pdf"
            and p["tier"] != "Reject"
        ):
            use.append(p)
        elif main_pool(p):
            groups[(p["tier"] == "Reject", p["type"])].append(p)
    for (reject, t), g in groups.items():
        cap = {"method": 65 if reject else 38, "theory": 18, "resource": 12, "empirical": 16}[t]
        use.extend(sorted(g, key=lambda p: order(p["blind_id"], "material-order"))[:cap])
    return sorted(use, key=lambda p: order(p["blind_id"], "material-order")), ledger


def safe_copy(src, dst):
    src = guarded(src)
    dst = guarded(dst)
    if not dst.is_relative_to(OUT):
        raise ValueError("unexpected copy destination")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        # A copy isolates downstream OCR and redaction from original research files.
        shutil.copyfile(src, dst)


def assets():
    q, ledger = candidate_queue()
    write(OUT / "candidate-screening.json", ledger)
    catalog_rows = read(LOCAL / "history-expand/re2-23-members.json")
    catalog = {r[0]: r[1:] for r in catalog_rows}
    write(OUT / "asset-queue.json", [p["blind_id"] for p in q])

    def one(p):
        k = p["blind_id"]
        if p["gate"] == "cleared":
            return k, "certified"
        if p["carrier"] == "native_pdf":
            safe_copy(
                bound_file(LOCAL / "history-expand", p["pdf_path"], p["pdf_sha256"]),
                WORK / "history-expand" / p["pdf_path"],
            )
            return k, "native"
        for ext in ("md", "tex"):
            src = p["source"][ext]
            safe_copy(bound_file(LOCAL, src["cache_path"], src["sha256"]), WORK / src["cache_path"])
        src = p["source"]["md"]
        prefix = src["member"].rsplit("/", 1)[0] + "/"
        refs = sorted(
            set(
                re.findall(
                    r"!\[[^\]\n]*\]\((images/[\w.-]+\.jpg)\)", (WORK / src["cache_path"]).read_text()
                )
            )
        )
        if not refs:
            return k, "no_images"
        if any(prefix + ref not in catalog for ref in refs):
            return k, "missing_registered_image"
        targets = sorted((catalog[prefix + ref][0], ref, catalog[prefix + ref]) for ref in refs)
        base = WORK / "v3-screen/figures" / k
        if all(
            (base / Path(ref).name).exists() and zlib.crc32((base / Path(ref).name).read_bytes()) == v[4]
            for _, ref, v in targets
        ):
            return k, "cached_images"
        start = targets[0][0]
        last, ref, v = targets[-1]
        stop = last + 30 + len((prefix + ref).encode()) + v[1] + 256
        if stop - start > 32_000_000:
            return k, "range_exceeds_limit"
        chunk = OUT / "public/submission-members" / (k + ".bin")
        try:
            fetch(
                ARCHIVE + f"?download=true&part={start}-{stop-1}",
                chunk,
                byte_range=(start, stop - 1),
                timeout=90,
                maxsize=32_000_000,
            )
            raw = chunk.read_bytes()
            for off, ref, v in targets:
                at = off - start
                if raw[at : at + 4] != b"PK\x03\x04":
                    raise ValueError("invalid ZIP header")
                nl, ex = struct.unpack_from("<HH", raw, at + 26)
                if raw[at + 30 : at + 30 + nl].decode() != prefix + ref:
                    raise ValueError("foreign ZIP member")
                pos = at + 30 + nl + ex
                blob = raw[pos : pos + v[1]]
                image = zlib.decompress(blob, -15) if v[3] == 8 else blob
                if len(image) != v[2] or zlib.crc32(image) != v[4]:
                    raise ValueError("image fingerprint mismatch")
                write(base / Path(ref).name, image, raw=True)
            return k, "verified_images"
        except (OSError, ValueError, zlib.error) as err:
            return k, str(err)[:220]

    with ThreadPoolExecutor(6) as exe:
        results = dict(exe.map(one, q))
    write(OUT / "asset-status.json", results)
    print("asset results", dict(Counter(results.values())), flush=True)


def build_one(p, catalog, old):
    from scripts.reviewer_criteria.v3_screen import (
        gate as original,
        maintext_gate as mg,
        maintext_sources as ms,
        maintext_view as view,
    )
    from scripts.reviewer_criteria.v3_screen.vision import ocr
    import pymupdf

    k = p["blind_id"]
    flags = set()
    evidence = []
    if p["gate"] == "cleared":
        row = old[k]
        packet = read(bound_file(LOCAL / "v3-maintext/packets", k + ".json", row["packet_sha256"]))
        for b in packet["blocks"]:
            for fig in b["figures"]:
                safe_copy(
                    bound_file(LOCAL, fig["file"], fig["sha256"]),
                    OUT / "visuals" / (fig["sha256"] + ".jpg"),
                )
                fig["file"] = "visuals/" + fig["sha256"] + ".jpg"
        return packet, {
            "pass": True,
            "source": "historical_certificate",
            "original_packet_sha256": row["packet_sha256"],
            "reasons": [],
        }
    if p["carrier"] == "native_pdf":
        flags, blocks, proof = original.pdf_parts(p, WORK)
        optical = []
        with pymupdf.open(WORK / "history-expand" / p["pdf_path"]) as doc:
            for page in doc:
                raw = page.get_pixmap(dpi=140, alpha=False).tobytes("png")
                scan = ocr(raw, WORK / "v3-screen/ocr")
                optical.append(scan["sha256"])
                evidence.extend([page.get_text(sort=True), scan.get("text", "")])
                for link in page.get_links():
                    if link.get("uri"):
                        rect = link["from"]
                        evidence.append(
                            page.get_textbox(
                                pymupdf.Rect(0, max(0, rect.y0 - 25), page.rect.width, rect.y1 + 16)
                            )
                            + " "
                            + link["uri"]
                        )
    else:
        flags, blocks, proof = original.md_parts(p, WORK, catalog, defer=ms.DEFER)
        for ext in ("md", "tex"):
            evidence.append((WORK / p["source"][ext]["cache_path"]).read_text())
        for image in sorted((WORK / "v3-screen/figures" / k).glob("*.jpg")):
            evidence.append(ocr(image.read_bytes(), WORK / "v3-screen/ocr").get("text", ""))
    flags = set(flags) - ms.DEFER
    hits = [
        {"url": url, "left": left, "right": right, "source": "original"}
        for x in evidence
        for url, left, right in ms.address_hits(x)
    ]
    holds, classes = mg.link_check(p, hits)
    if holds:
        flags.add("author_or_unresolved_project")
    if any(ms.STATUS.search(x[:4000]) for x in evidence):
        flags.add("status_header")
    if not blocks:
        flags.add("no_readable_main_body")
    for i, b in enumerate(blocks, 1):
        b["id"] = f"B{i:04d}"
    extra, notes = mg.main_integrity({"source": proof, "blind_id": k}, blocks)
    flags.update(extra)
    for idx, b in enumerate(mg.main_blocks(blocks)):
        text = b["text"]
        if re.search(r"\b[\w.-]+-(?:dev|team|lab)/[\w.-]+\s*:", text, re.I):
            flags.add("project_locator")
        if re.search(r"bounded (?:as below )?with probability\s*$", text, re.I):
            nxt = blocks[idx + 1]["text"] if idx + 1 < len(blocks) else ""
            if not re.search(r"(?i)(?:1\s*[-−]|probability|at least)", nxt[:80]):
                flags.add("incomplete_probability")
    result = {
        "pass": not flags,
        "source": "replicated_blind_gate",
        "reasons": sorted(flags),
        "identity_links": classes,
        "link_flags": holds,
        "main_checks": notes,
        "source_proof": proof,
        "blocks": len(blocks),
    }
    if flags:
        return None, result
    for b in blocks:
        b["text"] = view.mask_text(b["text"])
        processed = []
        for f in b["figures"]:
            obj = view.safe_figure(
                WORK, WORK / "v3-maintext", f, optical[f["page"] - 1] if "pdf_sha256" in f else None
            )
            dst = OUT / "visuals" / (obj["sha256"] + ".jpg")
            safe_copy(WORK / obj["file"], dst)
            processed.append(obj | {"file": "visuals/" + dst.name})
        b["figures"] = processed
    parts = [
        x.strip()
        for x in re.split(r"\n\s*\n|(?<=\.)\s+(?=[A-Z])", view.mask_text(p["intro"]))
        if x.strip()
    ]
    ib = []
    line = ""
    for x in parts:
        if line and len(line) + len(x) > 650:
            ib.append(line)
            line = ""
        line = (line + " " + x).strip()
    if line:
        ib.append(line)
    return {
        "intro": [{"id": f"I{i:03d}", "text": x} for i, x in enumerate(ib, 1)],
        "blocks": blocks,
    }, result


def gate():
    q, ledger = candidate_queue()
    catalog = {r[0]: r[1:] for r in read(LOCAL / "history-expand/re2-23-members.json")}
    old = {r["blind_id"]: r for r in rows(LOCAL / "v3-maintext/final-intake.jsonl.gz")}
    status = read(OUT / "asset-status.json") if (OUT / "asset-status.json").exists() else {}

    def one(p):
        k = p["blind_id"]
        receipt = OUT / "gates" / (k + ".json")
        if receipt.exists() and read(receipt).get("kind") == "final":
            return k, read(receipt)
        if p["gate"] != "cleared" and status.get(k) not in (
            "verified_images",
            "cached_images",
            "native",
            "no_images",
        ):
            return k, {"pass": False, "reasons": ["source_asset_unavailable"], "detail": status.get(k)}
        packet, result = build_one(p, catalog, old)
        if packet:
            result["packet_sha256"] = write(OUT / "packets" / (k + ".json"), packet)
        result["kind"] = "final"
        write(receipt, result)
        return k, result

    with ThreadPoolExecutor(6) as exe:
        out = dict(exe.map(one, q))
    write(OUT / "gate-ledger.json", out)
    print("qualified", sum(v["pass"] for v in out.values()), "/", len(out), flush=True)


def select(qualified, preferred=()):
    import numpy as np
    from scipy.optimize import milp, Bounds, LinearConstraint

    pool = sorted(
        (p for p in qualified if main_pool(p)), key=lambda p: order(p["blind_id"], "main-selection")
    )
    n = len(pool)
    variables = n + 2 * len(TYPES)
    forced = [p["gate"] == "cleared" or p["tier"] in ("Oral", "Spotlight") for p in pool]
    rank = np.linspace(0, 1, n, endpoint=False) / max(n, 1)
    if preferred:
        rank += [2 * (p["blind_id"] not in preferred) for p in pool]
    c = np.r_[rank, np.ones(2 * len(TYPES)) * 1000]
    lo = np.r_[np.array(forced, dtype=float), np.zeros(2 * len(TYPES))]
    hi = np.r_[np.ones(n), np.full(2 * len(TYPES), 100)]
    rows_, values = [], []
    for accepted in (True, False):
        rows_.append([int((p["tier"] != "Reject") == accepted) for p in pool] + [0] * (2 * len(TYPES)))
        values.append(50)
    for i, t in enumerate(TYPES):
        r = [(1 if p["tier"] != "Reject" else -1) if p["type"] == t else 0 for p in pool] + [0] * (
            2 * len(TYPES)
        )
        r[n + 2 * i] = -1
        r[n + 2 * i + 1] = 1
        rows_.append(r)
        values.append(0)
    opt = milp(
        c,
        integrality=np.ones(variables),
        bounds=Bounds(lo, hi),
        constraints=LinearConstraint(rows_, values, values),
    )
    if not opt.success:
        raise ValueError("insufficient qualified papers to lock 50/50")
    return [p for i, p in enumerate(pool) if opt.x[i] > 0.5]


def stability(main):
    out = []
    for rec in (True, False):
        g = [p for p in main if (p["tier"] != "Reject") == rec]
        counts = Counter(p["type"] for p in g)
        # Cover every nonempty stratum before distributing the remaining slots proportionally.
        quota = {t: int(counts[t] > 0) for t in TYPES}
        for _ in range(20 - sum(quota.values())):
            t = min(
                (t for t in TYPES if quota[t] < counts[t]),
                key=lambda t: (quota[t] * len(g) - 20 * counts[t], t),
            )
            quota[t] += 1
        for t in TYPES:
            out.extend(
                sorted((p for p in g if p["type"] == t), key=lambda p: order(p["blind_id"], "stability"))[
                    : quota[t]
                ]
            )
    return out


def validate_cohorts(primary, companion, stab):
    groups = [{p["blind_id"] for p in g} for g in (primary, companion, stab)]
    if (
        groups[0] & groups[1]
        or len(groups[0]) != len(primary)
        or len(primary) != 100
        or len(groups[1]) != len(companion)
        or len(companion) > 24
        or not groups[2] <= groups[0]
        or len(groups[2]) != len(stab)
        or len(stab) != 40
    ):
        raise ValueError("cohort overlap or size mismatch")
    if any(not main_pool(p) for p in primary) or any(p["carrier"] != "native_pdf" for p in companion):
        raise ValueError("wrong edition or carrier")
    if any(
        p["role"] == "confirmation"
        or not p["t_clearance"]
        or len(p["bound_scores"]) < 2
        or not p["deadline"]
        for p in primary + companion
    ):
        raise ValueError("ineligible source")
    if (
        sum(p["tier"] != "Reject" for p in primary) != 50
        or sum(p["tier"] != "Reject" for p in stab) != 20
    ):
        raise ValueError("decision imbalance")
    if len({p["family"] for p in primary + companion}) != len(primary) + len(companion):
        raise ValueError("family overlap")
    for decision in (True, False):
        if {p["type"] for p in primary if (p["tier"] != "Reject") == decision} != {
            p["type"] for p in stab if (p["tier"] != "Reject") == decision
        }:
            raise ValueError("stability sample omits a contribution stratum")


def apply_type_readings(qualified, ledger, notes):
    """Verify blind, manuscript-only source readings before joining decisions or sampling."""
    keys = {p["blind_id"] for p in qualified if "type_from_blind_body" in ledger[p["blind_id"]]}
    if set(notes) != keys:
        raise ValueError("unreviewed previously unclear candidate or unexpected reading")
    for p in qualified:
        k = p["blind_id"]
        if k not in notes:
            continue
        r = notes[k]
        if set(r) != {"type", "block_id", "quote", "anchor", "packet_sha256"} or r["type"] not in TYPES:
            raise ValueError("unblinded or invalid contribution adjudication")
        pkt = read(bound_file(OUT / "packets", k + ".json", r["packet_sha256"]))
        blocks = {b["id"]: b["text"] for b in pkt["blocks"] + pkt["intro"]}
        if (
            not r["anchor"]
            or r["anchor"] not in r["quote"]
            or r["quote"] not in blocks.get(r["block_id"], "")
        ):
            raise ValueError("contribution reading missing exact source evidence")
        prior = ledger[k]["type_from_blind_body"]
        ledger[k].update(
            provisional_rule_type=prior,
            type_from_blind_body=r["type"],
            evidence=r["quote"],
            evidence_block=r["block_id"],
        )
        p["type"] = r["type"]


def cohort():
    q, ledger = candidate_queue()
    gates = read(OUT / "gate-ledger.json")
    holds = (
        read(OUT / "independent-material-holds.json")
        if (OUT / "independent-material-holds.json").exists()
        else {}
    )
    qualified = [p for p in q if gates[p["blind_id"]]["pass"] and p["blind_id"] not in holds]
    for p in qualified:
        if p["carrier"] == "native_pdf" and p["type"] == "unclear":
            blocks = read(OUT / "packets" / (p["blind_id"] + ".json"))["blocks"]
            body = re.split(
                r"(?im)^\s*(?:references|bibliography)\s*$", "\n".join(b["text"] for b in blocks)
            )[0]
            p["type"], quote = classify(body)
            ledger[p["blind_id"]].update(type_from_blind_body=p["type"], evidence=quote)
    preferred = {p["blind_id"] for p in select(qualified)}
    notes = read(OUT / "audit/type-adjudication.json")
    apply_type_readings(qualified, ledger, notes)
    write(OUT / "candidate-screening.json", ledger)
    main = select(qualified, preferred)
    pdf = [p for p in qualified if p["carrier"] == "native_pdf"]
    p25 = [p for p in pdf if p["edition"] == "ICLR-2025"]
    accepted = [p for p in pdf if p["edition"] == "ICLR-2023" and p["tier"] != "Reject"]
    rejected = sorted(
        (p for p in pdf if p["edition"] == "ICLR-2023" and p["tier"] == "Reject"),
        key=lambda p: order(p["blind_id"], "paired-pdf"),
    )
    companion = p25 + accepted + rejected[: len(accepted)]
    stab = stability(main)
    if len(p25) != 13 or len(accepted) > len(rejected):
        raise ValueError("missing PDF comparison")
    validate_cohorts(main, companion, stab)
    ordered = sorted(main + companion, key=lambda p: p["blind_id"])
    short = [
        {
            k: p[k]
            for k in (
                "blind_id",
                "family",
                "edition",
                "tier",
                "type",
                "carrier",
                "role",
                "deadline",
                "bound_scores",
                "gate",
                "t_clearance",
            )
        }
        | {
            "cohort": "main" if main_pool(p) else "pdf",
            "stability": p in stab,
            "packet_sha256": gates[p["blind_id"]]["packet_sha256"],
        }
        for p in ordered
    ]
    value = {
        "seed": "fulltext-stage1a-20261211-v1",
        "papers": short,
        "materials_hash": digest(OUT / "gate-ledger.json"),
        "type_readings_sha256": digest(OUT / "audit/type-adjudication.json"),
        "seeded_provisional_main_replacements": len(preferred - {p["blind_id"] for p in main}),
        "main_n": len(main),
        "pdf_n": len(companion),
        "m": len(accepted),
        "stability_n": len(stab),
        "unresolved_pdf_quarantine": archive_selections()["unresolved_pdf_quarantine"],
    }
    lock = OUT / "cohorts.lock.json"
    if lock.exists() and read(lock) != value:
        old = read(lock)
        # The provisional lock mistakenly excluded native-PDF candidates solely
        # for missing contribution type. Permit this specific, recorded correction.
        oldmain = [r for r in old["papers"] if r["cohort"] == "main"]
        oldids = {r["blind_id"] for r in old["papers"]}
        newids = {r["blind_id"] for r in short}
        repaired = set(archive_selections()["repaired_pdf"])
        if (
            digest(lock) == "f360c31ccc9e1c8fb0bae101e4b969c76cd102666530929ece6827c3311f0ef2"
            and old["m"] == value["m"] == 2
        ):
            write(OUT / "audit/pre-adjudication-cohort.json", old)
        elif (
            old["m"] != 1
            or not oldids <= newids
            or oldmain != [r for r in short if r["cohort"] == "main"]
            or any(
                r["tier"] != "Reject" and r["blind_id"] not in repaired
                for r in short
                if r["blind_id"] not in oldids
            )
        ):
            raise ValueError("cohort lock would change")
        else:
            write(OUT / "audit/provisional-cohort.json", old)
    write(lock, value)
    print("locked", len(main), len(companion), len(stab), flush=True)
