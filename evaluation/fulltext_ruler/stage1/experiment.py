"""Build actual Responses batch records offline. Dependencies use fixed-width selectors."""

import base64
from collections import Counter
from decimal import Decimal
import gzip
import json
from pathlib import Path
from .common import OUT as ARCHIVE, RUN as OUT, read, sha, wire, write
from ..data import bound_file, digest, guarded
from .run_files import snapshot, ARCHIVED_MANIFEST
from ..engineering import tokenizer
from .billing import LIMIT, quote_cost
from .protocol import (
    ARMS,
    GENERAL,
    RISKS,
    CONTEXT,
    SELECT,
    MODEL,
    catalog,
    quote_valid,
    schema,
    selectors_schema,
)


def make_row(key, arm, rep, prompt, content, fmt, cap):
    custom = key + "-" + arm + "-" + rep
    return {
        "custom_id": custom,
        "method": "POST",
        "url": "/v1/responses",
        "body": {
            "model": MODEL,
            "store": False,
            "reasoning": {"effort": "medium"},
            "input": [{"role": "developer", "content": prompt}, {"role": "user", "content": content}],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "blind_scientific_read",
                    "strict": True,
                    "schema": fmt,
                }
            },
            "max_output_tokens": cap,
            "prompt_cache_key": "fulltext1-" + custom,
        },
    }


def textpart(text):
    return {"type": "input_text", "text": text}


def material(packet):
    blocks = packet["blocks"]
    parts = [textpart("\n\n".join("[" + b["id"] + "] " + b["text"] for b in blocks))]
    sizes = []
    for b in blocks:
        for f in b["figures"]:
            path = bound_file(ARCHIVE, f["file"], f["sha256"])
            raw = path.read_bytes()
            if not raw.startswith(b"\xff\xd8"):
                raise ValueError("expected frozen JPEG")
            parts.append(textpart("Original figure/page from [" + b["id"] + "]"))
            parts.append(
                {
                    "type": "input_image",
                    "detail": "high",
                    "image_url": "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii"),
                }
            )
            sizes.append(f["size"])
    return parts, sizes


def card_view(cards):
    from scripts.reviewer_criteria.v3_screen.maintext_view import mask_text

    return [
        {
            k: (mask_text(c[k]) if k == "abstract" else c[k])
            for k in (
                "prior_work_id",
                "title",
                "abstract",
                "public_month",
                "public_upper_utc",
                "matched_terms",
                "source_blocks",
            )
        }
        for c in cards
    ]


def bind_slots(row, slots):
    start = "Selected introduction claim slots "
    parts = row["body"]["input"][1]["content"]
    selected = [p for p in parts if p.get("text", "").startswith(start)]
    if len(selected) != 1:
        raise ValueError("wrong number of claim selector fields")
    selected[0]["text"] = start + wire(slots)


CAPS = {"V1": 4096, "claims": 1280, "A": 4608, "B": 5632, "C": 5120, "D": 6144}


def build(p, packet, cards, intro, legacy_claims, parts, *, v1=None):
    from scripts.reviewer_criteria import clean_gate

    k = p["blind_id"]
    cat = catalog(packet["intro"])
    intro_wire = wire(packet["intro"])
    if not cat:
        raise ValueError("no extractive claim candidates")
    pure = (
        v1
        if v1 is not None
        else clean_gate.item({"blind_id": k, "edition": p["edition"], "introduction": intro}, "numbered")
    )
    pure["custom_id"] = k + "-V1-r1"
    yield "V1", "r1", pure, None
    for rep in (("r1", "r2") if p["stability"] else ("r1",)):
        front = make_row(
            k,
            "claims",
            rep,
            SELECT,
            [textpart(intro_wire), textpart(wire(cat))],
            selectors_schema(cat),
            CAPS["claims"],
        )
        dep = front["custom_id"]
        yield "claims", rep, front, None
        for arm in ARMS:
            prompt = GENERAL
            pre = []
            if arm in ("B", "D"):
                prompt += "\n" + RISKS
                pre.append(
                    textpart(
                        "Catalog of exact introduction passages. Assess only the claim-bearing passages at the selected slots.\n"
                        + wire(cat)
                    )
                )
                pre.append(textpart("Selected introduction claim slots " + wire(["00", "00", "00"])))
            if arm in ("C", "D"):
                prompt += "\n" + CONTEXT
                pre.append(textpart("Frozen prior literature\n" + wire(card_view(cards))))
            row = make_row(k, arm, rep, prompt, pre + parts, schema(arm), CAPS[arm])
            yield arm, rep, row, dep if arm in ("B", "D") else None


def plan():
    from .protocol import body_ids

    snapshot()
    roster_bytes = guarded(OUT / "cohorts.lock.json").read_bytes()
    card_bytes = guarded(OUT / "cards.json").read_bytes()
    cohort_fp, cards_fp = sha(roster_bytes), sha(card_bytes)
    roster, cards = json.loads(roster_bytes)["papers"], json.loads(card_bytes)
    if set(cards) != {p["blind_id"] for p in roster}:
        raise ValueError("frozen cards incomplete")
    archived = read(bound_file(ARCHIVE, "request-manifest.json", ARCHIVED_MANIFEST))
    tokens = tokenizer()
    historical = read(ARCHIVE / "summary.json")["billing"]["historical_visual_calibration"]
    manifest = {}
    copies = Counter()
    expected = {"V1": 1188, "claims": 320, "A": 1250, "B": 1850, "C": 1650, "D": 2200}
    for p in roster:
        k = p["blind_id"]
        packet = read(bound_file(OUT / "packets", k + ".json", p["packet_sha256"]))
        if not body_ids(packet["blocks"]):
            raise ValueError("no admissible main-body citation blocks")
        parts, sizes = material(packet)
        v = archived[k + "-V1-r1"]
        frozen = guarded(ARCHIVE / v["path"])
        raw_v1 = gzip.decompress(frozen.read_bytes())
        if sha(raw_v1) != v["sha256"]:
            raise ValueError("V1 archive changed")
        for arm, rep, row, dep in build(p, packet, cards[k], None, None, parts, v1=json.loads(raw_v1)):
            if row["body"]["max_output_tokens"] != CAPS[arm]:
                raise ValueError("unapproved output cap")
            if dep:
                # All possible two-digit selectors have identical local token length.
                # The sentinel is replaced only after a validated real response.
                bind_slots(
                    row,
                    [x["slot"] for x in catalog(packet["intro"])[:3]]
                    + (["00"] * max(0, 3 - len(catalog(packet["intro"])))),
                )
            cid = row["custom_id"]
            raw = (wire(row) + "\n").encode()
            fp = sha(raw)
            im = sizes if arm in ARMS else []
            budget = quote_cost(row["body"], im, tokens, historical, expected[arm])
            name = "requests/" + rep + "/" + arm + "/" + cid + ".json.gz"
            write(OUT / name, gzip.compress(raw, compresslevel=1, mtime=0), raw=True)
            manifest[cid] = {
                "arm": arm,
                "round": rep,
                "blind_id": k,
                "path": name,
                "sha256": fp,
                "dependency": dep,
                "source_packet_sha256": p["packet_sha256"],
                "bytes": len(raw),
                **budget,
            }
            copies[(arm, rep)] += 1
    upper = sum(Decimal(r["upper_usd"]) for r in manifest.values())
    total = lambda f: sum((Decimal(str(v[f])) for v in manifest.values()), Decimal())
    by_arm = {}
    for arm, rep in sorted(copies):
        group = [r for r in manifest.values() if r["arm"] == arm and r["round"] == rep]
        by_arm[arm + "-" + rep] = {
            "requests": len(group),
            **{
                f: sum(r[f] for r in group)
                for f in (
                    "text_o200k",
                    "literal_message_o200k",
                    "schema_o200k",
                    "image_count",
                    "visual_expected",
                    "visual_reserve",
                    "max_output_tokens",
                    "expected_output",
                )
            },
            **{
                f: str(sum(Decimal(r[f]) for r in group))
                for f in ("expected_usd", "upper_usd", "one_patch_stress_usd")
            },
        }
    if digest(OUT / "cohorts.lock.json") != cohort_fp or digest(OUT / "cards.json") != cards_fp:
        raise ValueError("frozen roster or cards changed during dry run")
    if len(manifest) != 902 or copies[("claims", "r1")] != 117 or copies[("claims", "r2")] != 40:
        raise ValueError("wrong Stage 1B allocation")
    write(OUT / "request-manifest.json", manifest)
    b = {
        "requests": len(manifest),
        "cached_claim_papers": 0,
        "by_arm": by_arm,
        "expected_usd": str(total("expected_usd")),
        "upper_usd": str(upper),
        "calibrated_cap_usd": str(upper),
        "one_patch_stress_usd": str(total("one_patch_stress_usd")),
        "limit_usd": str(LIMIT),
        "under_limit": upper < LIMIT,
        "one_patch_stress_under_limit": total("one_patch_stress_usd") < LIMIT,
        "provider_preflight_status": "not_run",
        "stage": "1B",
        "paid_submission_authorized": True,
        "release_condition": "Explicit Stage 1B authorization, successful server input counts for every frozen request and total charge with worst input rate and maximum output strictly below 65 USD. Recount all bound payloads and reconcile the entire ledger before scoring Batch uploads.",
        "historical_visual_calibration": historical,
        "expected_output_per_request_by_arm": expected,
        "observed_paid_requests": 0,
        "cards_sha256": cards_fp,
        "cohort_sha256": cohort_fp,
        "manifest_sha256": digest(OUT / "request-manifest.json"),
        "totals": {
            f: int(total(f))
            for f in (
                "text_o200k",
                "literal_message_o200k",
                "schema_o200k",
                "visual_expected",
                "visual_reserve",
                "image_count",
                "max_output_tokens",
                "expected_output",
                "framing_reserve",
            )
        },
    }
    write(OUT / "billing.json", b)
    print("dry run", len(manifest), "expected", b["expected_usd"], "conservative", str(upper), flush=True)
    return b
