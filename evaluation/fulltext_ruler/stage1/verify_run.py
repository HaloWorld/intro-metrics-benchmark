"""Verify all frozen request bodies against the actual reviewed manuscript and card inputs."""

from collections import Counter
from .common import RUN, OUT as ARCHIVE, read, write, wire, sha
from .run_files import snapshot, ARCHIVED_MANIFEST, COHORT_SHA, CARDS_SHA
from ..data import bound_file, digest
from .protocol import ARMS, sections, body_ids, SELECT
from .dispatch import payload, chunks, canary_order, select_canary
from .experiment import CAPS, material, card_view
from .billing import text_projection
from ..engineering import tokenizer


def coverage(papers):
    per = {}
    totals = Counter()
    for p in papers:
        blocks = read(bound_file(RUN / "packets", p["blind_id"] + ".json", p["packet_sha256"]))["blocks"]
        spans = sections(blocks)
        counts = Counter()
        counts.update(blocks=len(blocks), textual=len(spans), eligible=len(body_ids(blocks)))
        for b in blocks:
            kinds = {k for k, _, _ in spans.get(b["id"], [])}
            counts.update(kinds)
            counts["appendix_only"] += kinds == {"appendix"}
        per[p["blind_id"]] = dict(counts)
        totals.update(counts)
    result = {
        "papers": len(papers),
        "papers_all_with_body": all(v["eligible"] for v in per.values()),
        "papers_with_appendix": sum(v.get("appendix", 0) > 0 for v in per.values()),
        "totals": dict(totals),
        "eligible_of_textual": totals["eligible"] / totals["textual"],
        "eligible_of_all_blocks": totals["eligible"] / totals["blocks"],
        "per_paper": per,
        "unit": "A mixed block can cover two sections. Page image markers count only in all_blocks.",
    }
    write(RUN / "audit/block-coverage.json", result)
    return result


def verify():
    papers = snapshot()
    manifest = read(RUN / "request-manifest.json")
    bill = read(RUN / "billing.json")
    archive = read(bound_file(ARCHIVE, "request-manifest.json", ARCHIVED_MANIFEST))
    cards = read(RUN / "cards.json")
    enc = tokenizer()
    seen = set()
    counts = Counter()
    visuals = 0
    for p in papers:
        k = p["blind_id"]
        pkt = read(bound_file(RUN / "packets", k + ".json", p["packet_sha256"]))
        common, _ = material(pkt)
        for rep in (("r1", "r2") if p["stability"] else ("r1",)):
            for a in (("V1", "claims", *ARMS) if rep == "r1" else ("claims", *ARMS)):
                cid = k + "-" + a + "-" + rep
                m = manifest[cid]
                row = payload(m)
                b = row["body"]
                parts = b["input"][1]["content"]
                assert (
                    m["source_packet_sha256"] == p["packet_sha256"] and b["max_output_tokens"] == CAPS[a]
                )
                assert enc(text_projection(b)) == m["text_o200k"]
                assert m["dependency"] == (k + "-claims-" + rep if a in ("B", "D") else None)
                if a == "V1":
                    assert m["sha256"] == archive[cid]["sha256"]
                elif a == "claims":
                    assert b["input"][0]["content"] == SELECT and parts[0]["text"] == wire(pkt["intro"])
                else:
                    assert parts[-len(common) :] == common
                    assert b["prompt_cache_key"] == "fulltext1-" + cid
                    pfx = [v["text"] for v in parts[: -len(common)]]
                    ext = [v for v in pfx if v.startswith("Frozen prior literature\n")]
                    assert ext == (
                        ["Frozen prior literature\n" + wire(card_view(cards[k]))]
                        if a in ("C", "D")
                        else []
                    )
                    visuals += sum(v["type"] == "input_image" for v in common)
                assert m["bytes"] == len((wire(row) + "\n").encode())
                counts[a + "-" + rep] += 1
                seen.add(cid)
    assert seen == set(manifest) and len(seen) == 902 and visuals == bill["totals"]["image_count"]
    canary = select_canary(canary_order(papers), manifest)
    front = [k for k, m in manifest.items() if m["arm"] == "claims"]
    base = [k for k, m in manifest.items() if m["arm"] == "V1"]
    groups = [front, canary, base, *chunks(seen - set(front + canary + base), manifest)]
    size = [sum(manifest[k]["bytes"] for k in g) for g in groups]
    assert max(size) <= 140_000_000 and sorted(k for g in groups for k in g) == sorted(seen)
    assert bill["manifest_sha256"] == digest(RUN / "request-manifest.json")
    cov = coverage(papers)
    assert cov["papers_all_with_body"]
    out = {
        "passed": True,
        "requests": len(seen),
        "images": visuals,
        "counts": dict(counts),
        "initial_group_bytes": size,
        "manifest_sha256": bill["manifest_sha256"],
        "cards_sha256": CARDS_SHA,
        "cohort_sha256": COHORT_SHA,
        "coverage_sha256": digest(RUN / "audit/block-coverage.json"),
    }
    write(RUN / "audit/verification.json", out)
    return out
