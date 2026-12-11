"""Independently reopen every request, image and prior-work witness before reporting."""

import base64
from decimal import Decimal
from math import ceil
from functools import lru_cache
from urllib.parse import urlsplit, parse_qs
from .common import OUT, read, sha, wire, write
from ..data import defend_offline, digest
from ..engineering import tokenizer
from .billing import LIMIT, cost, text_projection
from .dispatch import payload
from .protocol import ARMS
from .literature import iso, month_bounds, terms, instant
from .literature_audit import parsed_atom
from .experiment import card_view


def verify():
    if not __debug__:
        raise RuntimeError("verification requires normal Python assertion checks")
    defend_offline()
    inv = read(OUT / "billing.json")
    manifest = read(OUT / "request-manifest.json")
    roster = read(OUT / "cohorts.lock.json")["papers"]
    cards = read(OUT / "cards.json")
    audit = read(OUT / "audit/retrieval.json")
    q = read(OUT / "queries.json")
    query_hashes = {}
    for svc, suffix in (("arxiv-search", "-ax.xml"), ("openalex", "-oa.json")):
        status = read(OUT / (svc + "-status.json"))
        if set(status) != set(q):
            raise ValueError("search responses do not cover the frozen roster")
        for k, rec in status.items():
            params = parse_qs(urlsplit(rec["url"]).query)
            phrases = q[k]["terms"][:2]
            day = q[k]["cutoff"][:10].replace("-", "")
            if svc == "arxiv-search":
                text = " AND ".join('abs:"' + t + '"' for t in phrases)
                if params.get("search_query") != [
                    f"({text}) AND submittedDate:[200701010000 TO {day}2359]"
                ]:
                    raise ValueError("arXiv query changed")
            elif params.get("search") != [" ".join(phrases)] or params.get("filter") != [
                "to_publication_date:" + q[k]["cutoff"][:10]
            ]:
                raise ValueError("OpenAlex query changed")
            if not rec["ok"]:
                continue
            if svc == "openalex" and "sort=publication_date%3Adesc" not in rec["url"]:
                raise ValueError("unexpected OpenAlex ordering")
            if svc == "arxiv-search" and "sortBy=submittedDate" not in rec["url"]:
                raise ValueError("unexpected arXiv ordering")
            path = rec.get("raw", "public/search/" + k + suffix)
            query_hashes[svc + "-" + k] = {"url": rec["url"], "raw": path, "sha256": digest(OUT / path)}
    write(OUT / "audit/search-response-lock.json", query_hashes)
    assert inv["manifest_sha256"] == digest(OUT / "request-manifest.json") and inv[
        "cards_sha256"
    ] == audit["cards_sha256"] == digest(OUT / "cards.json")
    assert audit["paper_count"] >= 20 and audit["observed_leaks"] == audit["unresolved"] == 0
    tokens = tokenizer()
    expected = {}
    images_total = 0
    raw_bytes = 0
    image_sizes = {}
    from .cohorts import validate_cohorts
    from rapidfuzz.fuzz import ratio, token_sort_ratio
    from ..retrieval import normalize
    from PIL import Image

    families = read(OUT / "private/earliest.json")

    validate_cohorts(
        [r for r in roster if r["cohort"] == "main"],
        [r for r in roster if r["cohort"] == "pdf"],
        [r for r in roster if r["stability"]],
    )
    for p in roster:
        k = p["blind_id"]
        packet = read(OUT / "packets" / (k + ".json"))
        expected[k] = {}
        assert digest(OUT / "packets" / (k + ".json")) == p["packet_sha256"]
        blocks = packet["blocks"]
        texts = {b["id"]: b["text"] for b in blocks}
        for t, ids in q[k]["evidence"].items():
            assert ids and all(b in texts and t in terms(texts[b]) for b in ids)
        assert len(cards[k]) <= 8 and len(set(c["prior_work_id"] for c in cards[k])) == len(cards[k])
        for c in cards[k]:
            aid = c["arxiv_id"]
            t, a = normalize(c["title"]), normalize(c["abstract"])
            for f in families[k]["family"]:
                ft = normalize(f["title"])
                assert "arxiv:" + aid not in f["ids"]
                assert max(ratio(t, ft), token_sort_ratio(t, ft), ratio(a, normalize(f["abstract"]))) < 75
            doc = parsed_atom(c["raw"], c["raw_sha256"])[aid]
            assert doc["version"] == 1 and doc["title"] == c["title"] and doc["abstract"] == c["abstract"]
            assert month_bounds(aid)[1] < instant(p["deadline"]) and c["public_upper_utc"] == iso(
                month_bounds(aid)[1]
            )
        blocktext = "\n\n".join("[" + b["id"] + "] " + b["text"] for b in blocks)
        image_hashes = [f["sha256"] for b in blocks for f in b["figures"]]
        for block in blocks:
            for fig in block["figures"]:
                h = fig["sha256"]
                if h not in image_sizes:
                    with Image.open(OUT / fig["file"]) as image:
                        if image.format != "JPEG":
                            raise ValueError("unexpected raster format")
                        image_sizes[h] = image.size
                assert list(image_sizes[h]) == fig["size"]
        geom = sum(ceil(image_sizes[h][0] / 16) * ceil(image_sizes[h][1] / 16) for h in image_hashes)
        for arm in ("V1", "claims", *ARMS):
            rounds = ["r1"] + (["r2"] if p["stability"] and arm != "V1" else [])
            for rep in rounds:
                cid = k + "-" + arm + "-" + rep
                if arm == "claims" and rep == "r1" and k in read_cached():
                    continue
                m = manifest[cid]
                row = payload(m)
                body = row["body"]
                raw_bytes += m["bytes"]
                assert tokens(text_projection(body)) == m["text_o200k"]
                assert Decimal(m["upper_usd"]) == cost(m["upper_input"], body["max_output_tokens"])
                image_count = len(image_hashes) if arm in ARMS else 0
                patches = geom if image_count else 0
                assert (
                    m["visual_reserve"]
                    == ceil(patches * inv["historical_visual_calibration"]["reserve_per_patch"])
                    + 256 * image_count
                )
                assert m["upper_input"] == m["text_o200k"] + m["visual_reserve"] + 512
                assert Decimal(m["one_patch_stress_usd"]) == cost(
                    m["text_o200k"] + patches + 256 * image_count + 512, body["max_output_tokens"]
                )
                if arm in ARMS:
                    content = body["input"][1]["content"]
                    assert sum(v.get("text") == blocktext for v in content) == 1
                    actual = [
                        sha(base64.b64decode(v["image_url"].split(",", 1)[1], validate=True))
                        for v in content
                        if v["type"] == "input_image"
                    ]
                    assert actual == image_hashes and len(actual) == m["image_count"]
                    assert geom == m["patches_16"]
                    images_total += len(actual)
                    have = [
                        c["text"]
                        for c in content
                        if c.get("text", "").startswith("Frozen prior literature\n")
                    ]
                    assert have == (
                        ["Frozen prior literature\n" + wire(card_view(cards[k]))]
                        if arm in ("C", "D")
                        else []
                    )
                    deps = [
                        v.get("text", "")
                        for v in content
                        if v.get("text", "").startswith("Selected introduction claim slots ")
                    ]
                    assert len(deps) == (1 if arm in ("B", "D") else 0)
                elif arm == "V1":
                    assert (
                        isinstance(body["input"][1]["content"], str)
                        and "introduction" in body["input"][1]["content"]
                    )
                expected[k][arm, rep] = cid
    allids = {cid for e in expected.values() for cid in e.values()}
    assert allids == set(manifest) and len(allids) == inv["requests"]
    assert (
        sum(r["image_count"] for r in manifest.values()) == images_total == inv["totals"]["image_count"]
    )
    cost_total = sum(Decimal(v["upper_usd"]) for v in manifest.values())
    assert cost_total == Decimal(inv["upper_usd"])
    stress = sum(Decimal(v["one_patch_stress_usd"]) for v in manifest.values())
    assert stress == Decimal(inv["one_patch_stress_usd"])
    total = {
        "verified_requests": len(allids),
        "verified_image_occurrences": images_total,
        "unique_raster_dimensions_verified": len(image_sizes),
        "request_wire_bytes": raw_bytes,
        "uncorrupted_v1_cards": sum(map(len, cards.values())),
        "all_frozen_cards_rechecked_for_family_similarity": True,
        "calibrated_under_budget": cost_total < LIMIT,
        "one_patch_stress_under_budget": stress < LIMIT,
        "provider_preflight_status": "not_run",
        "local_model_requests": 0,
        "manifest_sha256": digest(OUT / "request-manifest.json"),
        "search_response_lock_sha256": digest(OUT / "audit/search-response-lock.json"),
        "exact_text_tokens": sum(r["text_o200k"] for r in manifest.values()),
    }
    write(OUT / "audit/verification.json", total)
    print(
        "verified requests/images/cards",
        len(allids),
        images_total,
        total["uncorrupted_v1_cards"],
        flush=True,
    )
    return total


@lru_cache(1)
def read_cached():
    return read(OUT / "claims-cache.json")
