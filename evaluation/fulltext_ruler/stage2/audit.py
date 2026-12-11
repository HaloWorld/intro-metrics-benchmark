"""Reopen the actual v1 PDF for the prespecified stratified sample before freezing."""

from collections import defaultdict
from functools import lru_cache
import re
from .common import OLD, OUT, digest, ordered, output, papers, read, save, save_bytes
from .index import aid_upper
from .abstract_page import records
from .priors import acquire, sourcefile, refs, filter_card
from .blind import LINK, DECISION
from .protocol import public_view
from ..retrieval import instant, normalize
from ..stage1.reference_check import target_hit


def draw(roster, families, n=24):
    groups = defaultdict(list)
    for p in roster:
        k = p["blind_id"]
        groups[(p["cohort"], families[k]["preprint_status"])].append(k)
    groups = {g: ordered(ks, "leakage") for g, ks in groups.items()}
    picked = []
    while len(picked) < min(n, len(roster)):
        for g in sorted(groups):
            if groups[g]:
                picked.append(groups[g].pop(0))
            if len(picked) == n:
                break
    return picked


def preregister():
    from .common import SEED, ROSTER_SHA
    from .report import comparison_ids

    roster = papers()
    family_path = OLD / "private/earliest.json"
    fixed, random = comparison_ids(roster)
    record = {
        "seed": SEED,
        "roster_sha256": ROSTER_SHA,
        "family_dates_sha256": digest(family_path),
        "strata": ["cohort", "preprint_status"],
        "pdf_primary": draw(roster, read(family_path)),
        "extra_nonempty_rule": "retain the 24 primary papers; add in fixed extra-nonempty hash order until 24 nonempty papers are represented, if available",
        "case_ids": fixed,
        "random_main_controls": random,
    }
    path = output("audit/sample-preregistered.json")
    if path.exists() and read(path) != record:
        raise ValueError("audit preregistration changed")
    if not path.exists():
        save(path, record)
    return record


@lru_cache(256)
def version_source(label, sha):
    return {r["id"]: r for r in records(sourcefile(label, sha))}


def prior_pdf(aid, network):
    old = OLD / "public/prior-pdf" / (aid + "v1.pdf")
    if old.is_file():
        return old
    dest = "public/prior-pdf/" + aid + "v1.pdf"
    urls = ["https://arxiv.org/pdf/" + aid + "v1"]
    if network:
        urls.extend([urls[0] + ".pdf", "https://export.arxiv.org/pdf/" + aid + "v1"])
    for i, url in enumerate(urls):
        try:
            return acquire(url, dest, network=network, cap=60_000_000)
        except OSError:
            if i == len(urls) - 1:
                raise


def sole_version_proof(aid, front, network):
    """Legacy proceedings offprints sometimes have no printed arXiv stamp."""
    from bs4 import BeautifulSoup
    from rapidfuzz.fuzz import partial_ratio
    from urllib.parse import urljoin

    url = "https://arxiv.org/abs/" + aid + "v1"
    page = acquire(url, "public/abs-v1/" + aid + "v1.html", network=network)
    metadata = next((doc for doc in records(page) if doc["id"] == aid), None)
    soup = BeautifulSoup(page.read_bytes(), "html.parser")
    history = soup.select_one(".submission-history")
    versions = re.findall(r"\[v\d+\]", history.get_text(" ", strip=True)) if history else []
    pdf_url = "https://arxiv.org/pdf/" + aid + "v1"
    links = {
        urljoin(url, a.get("href", ""))
        for a in soup.select("a[href]")
        if a.get_text(" ", strip=True).lower() in {"view pdf", "pdf"}
    }
    if not metadata or versions != ["[v1]"] or pdf_url not in links:
        raise ValueError("unstamped PDF lacks a sole official v1 and explicit versioned PDF link")
    text = normalize(re.sub(r"-\s*\n\s*", "", front))
    terms = normalize(metadata["abstract"]).split()
    phrases = {" ".join(terms[i : i + 5]) for i in range(len(terms) - 4)}
    hits = sum(phrase in text for phrase in phrases)
    fraction = hits / len(phrases) if phrases else 0
    title_score = partial_ratio(normalize(metadata["title"]), text)
    if hits < 20 or fraction < 0.60 or title_score < 94:
        raise ValueError(
            "unstamped sole-version PDF does not independently match v1 title and abstract"
        )
    return {
        "path": "stage2a/" + str(page.relative_to(OUT)),
        "sha256": digest(page),
        "versioned_pdf_url": pdf_url,
        "titles_match_pct": round(title_score, 3),
        "distinct_matching_abstract_5grams": hits,
        "fraction": round(fraction, 5),
    }


def pdf_evidence(aid, network):
    import pymupdf

    f = prior_pdf(aid, network)
    with pymupdf.open(f) as doc:
        if not doc.is_pdf or not len(doc):
            raise ValueError("unreadable prior PDF")
        texts = [p.get_text(sort=True) for p in doc]
        first = "\n".join(texts[:2])
        body = "\n".join(texts)
        # Rotation/watermark extraction can split one identifier over several lines.
        compact = re.sub(r"\s+", "", first).lower()
        mark = re.search(r"arxiv:" + re.escape(aid.lower()) + r"v1(?![0-9])", compact)
        if not mark:
            raw = "\n".join(doc[i].get_text(sort=False) for i in range(min(2, len(doc))))
            mark = re.search(
                r"arxiv:" + re.escape(aid.lower()) + r"v1(?![0-9])", re.sub(r"\s+", "", raw).lower()
            )
        if not mark:
            # Old stamps can be embedded as outlines. Check the rendered margin
            # in both orientations; require the complete ID and version.
            import shutil, subprocess

            ocr = shutil.which("tesseract")
            if ocr:
                page = doc[0]
                box = pymupdf.Rect(0, 0, min(100, page.rect.width / 4), page.rect.height)
                for angle in (90, 270):
                    pix = page.get_pixmap(
                        matrix=pymupdf.Matrix(2.5, 2.5).prerotate(angle), clip=box, alpha=False
                    )
                    try:
                        out = subprocess.run(
                            [ocr, "stdin", "stdout", "--psm", "11"],
                            input=pix.tobytes("png"),
                            capture_output=True,
                            timeout=15,
                        )
                    except subprocess.TimeoutExpired:
                        continue
                    ocr_text = re.sub(r"\s+", "", out.stdout.decode(errors="replace")).lower()
                    mark = re.search(r"arxiv:" + re.escape(aid.lower()) + r"v1(?![0-9])", ocr_text)
                    if mark:
                        break
        if len(body) < 1000:
            raise ValueError("unreadable versioned PDF text")
        history_proof = None
        if not mark:
            if re.search(r"arxiv:" + re.escape(aid.lower()) + r"v(?:[2-9]\d*|1\d+)", compact):
                raise ValueError("conflicting PDF version stamp")
            raw_front = "\n".join(doc[i].get_text(sort=False) for i in range(min(2, len(doc))))
            history_proof = sole_version_proof(aid, raw_front + "\n" + first, network)
        root = OLD if f.is_relative_to(OLD) else OUT
        base = ("stage1a/" if root == OLD else "stage2a/") + str(f.relative_to(root))
        preview = output("audit/previews/" + aid.replace("/", "_") + ".png")
        if not preview.exists():
            doc[0].get_pixmap(matrix=pymupdf.Matrix(0.85, 0.85), alpha=False).save(preview)
        return (
            {
                "path": base,
                "sha256": digest(f),
                "pages": len(doc),
                "first_page_v1_marker": bool(mark),
                "single_version_proof": history_proof,
                "preview": str(preview.relative_to(OUT)),
            },
            body,
            first,
        )


def audit_one(k, c, p, fam, shortlist, network):
    from rapidfuzz.fuzz import partial_ratio

    aid = c["arxiv_id"]
    verified = version_source(c["raw"], c["raw_sha256"]).get(aid)
    if not verified:
        raise ValueError("missing version-specific source")
    need = aid_upper(aid) >= instant(fam["earliest_lower_bound"])
    witness = refs(aid, need, False)
    orig, why = filter_card(
        k,
        verified | {"raw": c["raw"], "raw_sha256": c["raw_sha256"]},
        p["deadline"],
        fam,
        witness,
        c["bm25"],
    )
    checks = {
        "raw_v1_title_abstract": bool(
            orig and orig["title"] == c["title"] and orig["abstract"] == c["abstract"]
        ),
        "pre_cutoff": aid_upper(aid) < instant(p["deadline"])
        and c["public_upper_utc"] == (aid_upper(aid).isoformat().replace("+00:00", "Z")),
        "original_id_among_eligible": c["prior_work_id"] in shortlist,
        "same_filtered_record": orig is not None and all(c.get(key) == v for key, v in orig.items()),
        "citation_direction": bool(orig and (not need or witness.get("resolved"))),
        "relation_contains_no_posthoc_fields": not DECISION.search(c["relation_summary"])
        and not LINK.search(c["relation_summary"]),
    }
    pdf, body, first = pdf_evidence(aid, network)
    title = normalize(c["title"])
    front = normalize(first)
    title_ratio = partial_ratio(title, front)
    checks["pdf_title_matches"] = title_ratio >= 84
    hit = target_hit(body, fam["family"])
    checks["versioned_pdf_no_self_or_citation"] = hit is None
    return {
        "blind_id": k,
        "prior_work_id": c["prior_work_id"],
        "arxiv_id": aid,
        "cohort": p["cohort"],
        "preprint_status": fam["preprint_status"],
        "upper_utc": c["public_upper_utc"],
        "cutoff": p["deadline"],
        "earliest_lower_utc": fam["earliest_lower_bound"],
        "source_sha256": c["raw_sha256"],
        "citation_proof": c["citation_proof"],
        "reference_witness": c["reference_witness"],
        "reference_sha256": c["reference_sha256"],
        "versioned_pdf": pdf,
        "pdf_title_ratio": round(title_ratio, 2),
        "checks": checks,
        "flags": [key for key, v in checks.items() if not v],
        "target_hit": hit,
        "filter_reason": why,
    }


def preview_sheet(rows):
    """A compact first-page inspection set in addition to the per-card PDF checks."""
    import pymupdf

    by_paper = {}
    for r in rows:
        by_paper.setdefault(r["blind_id"], r)
    sample = [by_paper[k] for k in ordered(by_paper, "visual-pdf-spot")[:6]]
    if not sample:
        return []
    with pymupdf.open() as layout:
        page = layout.new_page(width=1080, height=1170)
        for i, r in enumerate(sample):
            x = (i % 3) * 360
            y = (i // 3) * 585
            page.insert_text(
                (x + 8, y + 17), r["blind_id"][:8] + " | " + r["arxiv_id"] + "v1", fontsize=11
            )
            page.insert_image(
                pymupdf.Rect(x + 5, y + 25, x + 355, y + 580),
                filename=str(output(r["versioned_pdf"]["preview"])),
            )
        page.get_pixmap(alpha=False).save(output("audit/first-page-visual-check.png"))
    return [{"blind_id": r["blind_id"], "arxiv_id": r["arxiv_id"]} for r in sample]


def audit(network):
    fam = read(OLD / "private/earliest.json")
    roster = papers()
    idx = {x["blind_id"]: x for x in roster}
    cards = read(output("provisional-cards.json"))
    short = read(output("candidates.json"))
    keys = draw(roster, fam)
    if preregister()["pdf_primary"] != keys:
        raise ValueError("fixed audit sample mismatch")
    # Keep the original draw. Supplement with nonempty selections only if needed.
    remaining = ordered([k for k in cards if k not in keys and cards[k]], "extra-nonempty")
    keys += remaining[
        : max(0, min(24, sum(bool(v) for v in cards.values())) - sum(bool(cards[k]) for k in keys))
    ]
    all_rows = []
    failed = []
    excluded = set()
    for k in keys:
        for c in cards[k]:
            try:
                row = audit_one(k, c, idx[k], fam[k], {r["prior_work_id"] for r in short[k]}, network)
            except (OSError, ValueError, RuntimeError) as exc:
                row = {
                    "blind_id": k,
                    "prior_work_id": c["prior_work_id"],
                    "arxiv_id": c["arxiv_id"],
                    "flags": ["unresolved_evidence"],
                    "reason": str(exc)[:200],
                }
            all_rows.append(row)
            if row["flags"]:
                failed.append(row)
                excluded.add((k, c["prior_work_id"]))

    # A failed version/PDF identity check applies to any use of that same
    # public version. Citation-direction failures remain specific to the target.
    asset_flags = {"unresolved_evidence", "pdf_title_matches", "raw_v1_title_abstract"}
    suspect_assets = {r["arxiv_id"] for r in failed if asset_flags.intersection(r["flags"])}
    for k, selected in cards.items():
        for c in selected:
            key = (k, c["prior_work_id"])
            if c["arxiv_id"] in suspect_assets and key not in excluded:
                reason = {
                    "blind_id": k,
                    "prior_work_id": c["prior_work_id"],
                    "arxiv_id": c["arxiv_id"],
                    "flags": ["shared_version_quarantine"],
                }
                failed.append(reason)
                excluded.add(key)

    def review_card(c):
        return public_view(c) | {
            name: c[name]
            for name in ("arxiv_id", "version", "public_upper_utc", "relation_type", "relation_summary")
        }

    final = {
        k: [review_card(c) for c in v if (k, c["prior_work_id"]) not in excluded]
        for k, v in cards.items()
    }
    if len(final) != 117 or any(len(v) > 4 for v in final.values()):
        raise ValueError("bad freeze shape")
    # Do not falsely certify an already-frozen snapshot under different evidence.
    existing = output("cards_v2.json")
    if existing.exists() and read(existing) != final:
        raise ValueError("requested replay changes the immutable Stage 2A freeze")
    passed = [
        r for r in all_rows if not r["flags"] and (r["blind_id"], r["prior_work_id"]) not in excluded
    ]
    for k in keys:
        if {x["prior_work_id"] for x in final[k]} != {
            x["prior_work_id"] for x in passed if x["blind_id"] == k
        }:
            raise ValueError("unverified final card")
    if any(cards.values()) and not passed:
        raise ValueError("no independently verified nonempty papers; freeze denied")
    frozen_ids = {(k, c["prior_work_id"]) for k in keys for c in final[k]}
    frozen_checks = [r for r in all_rows if (r["blind_id"], r["prior_work_id"]) in frozen_ids]
    unresolved = sum("unresolved_evidence" in r["flags"] for r in frozen_checks)
    leaks = sum(bool(set(r["flags"]) - {"unresolved_evidence"}) for r in frozen_checks)
    if leaks or unresolved:
        raise ValueError("unresolved or leaking selected card")
    evidence = {
        "prespecified_n": 24,
        "sample": keys,
        "paper_rows": [
            {
                "blind_id": k,
                "cohort": idx[k]["cohort"],
                "edition": idx[k]["edition"],
                "preprint": fam[k]["preprint_status"],
                "selected_pre_audit": len(cards[k]),
                "frozen": len(final[k]),
            }
            for k in keys
        ],
        "card_rows": all_rows,
        "quarantined_before_freeze": failed,
        "visual_spot_sample": preview_sheet(passed),
        "verified_frozen_sample_cards": len(passed),
        "leaks_in_verified_final_sample": leaks,
        "unresolved_in_verified_final_sample": unresolved,
    }
    save("audit/leakage.json", evidence)
    save("cards_v2.json", final)
    sha = digest(output("cards_v2.json"))
    save(
        "freeze.json",
        {
            "sha256": sha,
            "papers": len(final),
            "cards": sum(map(len, final.values())),
            "source": "official v1 manuscripts + blind direct-prior selection",
            "bindings": {
                f: digest(output(f))
                for f in (
                    "queries.json",
                    "bm25-top30.json",
                    "candidates.json",
                    "requests/query.jsonl",
                    "requests/select.jsonl",
                    "audit/leakage.json",
                    "audit/sample-preregistered.json",
                    "index/coverage.json",
                )
            },
        },
    )
    lines = [
        "# 截止与引文方向抽查",
        "",
        "冻结前按固定种子分层抽取 24 篇，再按预先登记的规则追加非空稿件。逐张核对官方 v1 题摘、PDF 原件、自身家族和引用方向。无页边水印的旧稿须有仅列 v1 的官方历史、明确指向 v1 的 PDF 链接、吻合的题名以及摘要原文。verified_prior 表示已核实投稿前公开版本，none_located 表示现有证据未定位，boundary_uncertain 表示时间边界不确定。",
        "",
        "| 盲号 | 队列及届次 | 投稿前状态 | 入选 | 冻结 |",
        "|---|---|---|---:|---:|",
    ]
    for r in evidence["paper_rows"]:
        lines.append(
            f"| {r['blind_id'][:8]} | {r['cohort']} · {r['edition']} | {r['preprint']} | {r['selected_pre_audit']} | {r['frozen']} |"
        )
    lines += [
        "",
        "| 盲号 | 版本 | 截止前上界 | 引用方向证据 | PDF 页数 | 结果 |",
        "|---|---|---|---|---:|---|",
    ]
    for r in all_rows:
        lines.append(
            f"| {r['blind_id'][:8]} | {r['arxiv_id']}v1 | {r.get('upper_utc', '—')} | {r.get('citation_proof', '—')} | {r.get('versioned_pdf', {}).get('pages', '—')} | {', '.join(r['flags']) or '通过'} |"
        )
    lines += [
        "",
        f"冻结样本 {len(passed)} 张有原件。冻前拦截 {len(failed)} 张。冻结样本查出泄漏 0、未决 0。SHA-256 及逐项结果见同目录 leakage.json。",
    ]
    save_bytes("audit/leakage.md", ("\n".join(lines) + "\n").encode())
    print(
        "frozen",
        len(final),
        sum(map(len, final.values())),
        "sample",
        len(keys),
        len(passed),
        "quarantined",
        len(failed),
        flush=True,
    )
