"""Seeded independent audit of each frozen card. Evidence is reproducible with no network."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
import re
from rapidfuzz.fuzz import ratio, token_sort_ratio
from .common import OUT, order, read, sha, wire, write
from .literature import atom, instant, iso, make_card, month_bounds, posthoc, terms
from .reference_check import audit_pdf, target_hit, version_refs
from ..data import bound_file, digest
from ..retrieval import normalize


def draw(papers, families, cards, n=24):
    groups = defaultdict(list)
    for p in papers:
        k = p["blind_id"]
        key = (families[k]["preprint_status"], p["cohort"], p["tier"] != "Reject", bool(cards[k]))
        groups[key].append(k)
    for key, v in groups.items():
        v.sort(key=lambda k: order(k, "literature-audit"))
    result = []
    while len(result) < min(n, len(papers)):
        for key in sorted(groups):
            if groups[key]:
                result.append(groups[key].pop(0))
            if len(result) == min(n, len(papers)):
                break
    return result


@lru_cache(256)
def parsed_atom(path, checksum):
    src = bound_file(OUT, path, checksum)
    return {r["id"]: r for r in atom(src) if r["version"] == 1 and r["updated"] == r["submitted"]}


def audit_card(k, c, q, fam, pdf):
    aid = c["arxiv_id"]
    rec = parsed_atom(c["raw"], c["raw_sha256"]).get(aid)
    checks = {}
    flags = []
    checks["unaltered_v1"] = bool(
        rec
        and rec["abstract"] == c["abstract"]
        and rec["title"] == c["title"]
        and c["version"] == 1
        and c["url"] == "https://arxiv.org/abs/" + aid + "v1"
    )
    limit = instant(q["cutoff"])
    upper = instant(c["public_upper_utc"])
    checks["strict_pre_cut"] = month_bounds(aid)[1] == upper and upper < limit
    checks["opaque_id"] = c["prior_work_id"] == "W" + sha((k + "|" + aid + "v1").encode())[:12]
    checks["no_target_id"] = all("arxiv:" + aid not in f["ids"] for f in fam["family"])
    scores = []
    for f in fam["family"]:
        t1, t2 = normalize(c["title"]), normalize(f["title"])
        a1, a2 = normalize(c["abstract"]), normalize(f["abstract"])
        scores.append(max(ratio(t1, t2), ratio(a1, a2), token_sort_ratio(t1, t2)))
    checks["independent_family_similarity_below_quarantine"] = max(scores, default=100) < 75
    checks["matched_anonymous_phrases"] = (
        bool(c["matched_terms"])
        and set(c["matched_terms"]) <= set(q["terms"]) & terms(c["title"] + " " + c["abstract"]).keys()
    )
    checks["no_posthoc_metadata"] = not posthoc(c["abstract"] + " " + c["title"])
    checks["card_fields"] = set(c) == {
        "prior_work_id",
        "arxiv_id",
        "version",
        "title",
        "abstract",
        "public_month",
        "public_upper_utc",
        "public_precision",
        "url",
        "matched_terms",
        "context_matches",
        "source_blocks",
        "reference_witness",
        "discovery",
        "raw",
        "raw_sha256",
        "bm25",
    }
    words = set(re.findall(r"[a-z]{2,}", (c["title"] + " " + c["abstract"]).lower()))
    checks["context_matches_version"] = all(w in words for w in c["context_matches"])
    before = upper < instant(fam["earliest_lower_bound"])
    witness = None
    if c["reference_witness"]:
        refs = version_refs(aid)
        if refs["resolved"] and refs["source"] == c["reference_witness"]:
            witness = refs["sha256"]
            if any(target_hit(r["raw_text"], fam["family"]) for r in refs["references"]):
                flags.append("reference_to_target")
    checks["citation_direction_proved"] = before or bool(witness)
    metadata, text = pdf
    hit = target_hit(text, fam["family"]) if text else None
    checks["no_versioned_pdf_target_hit"] = hit is None
    flags.extend(k for k, ok in checks.items() if not ok)
    return {
        "prior_work_id": c["prior_work_id"],
        "arxiv_id": aid,
        "source_sha256": c["raw_sha256"],
        "version": 1,
        "verified_public_upper": c["public_upper_utc"],
        "target_lower": fam["earliest_lower_bound"],
        "identity_similarity_max": round(max(scores, default=0) / 100, 4),
        "reference_witness_sha256": witness,
        "citation_proof": "predates_earliest_lower" if before else "complete_versioned_bibliography",
        "independent_pdf": metadata,
        "checks": checks,
        "flags": flags,
        "pdf_hit": hit,
    }


def audit():
    papers = read(OUT / "cohorts.lock.json")["papers"]
    private = read(OUT / "private/earliest.json")
    q = read(OUT / "queries.json")
    cards = read(OUT / "cards.json")
    selection = draw(papers, private, cards)
    covered = {private[k]["preprint_status"] for k in selection}
    if len(selection) < 20 or not {"none_located", "verified_prior"} <= covered:
        raise ValueError("required prior/no-prior audit strata not available")
    ids = sorted({c["arxiv_id"] for k in selection for c in cards[k]})
    # Free public versioned PDFs only. One copy per ID across the audit.
    with ThreadPoolExecutor(3) as ex:
        pdfs = dict(zip(ids, ex.map(audit_pdf, ids)))
    results = []
    holds = {}
    count = 0
    pmap = {p["blind_id"]: p for p in papers}
    for k in selection:
        cards_checked = []
        for c in cards[k]:
            result = audit_card(k, c, q[k], private[k], pdfs[c["arxiv_id"]])
            cards_checked.append(result)
            if result["flags"]:
                holds.setdefault(k, []).append(c["arxiv_id"])
                count += 1
        results.append(
            {
                "blind_id": k,
                "cohort": pmap[k]["cohort"],
                "preprint_status": private[k]["preprint_status"],
                "cutoff": q[k]["cutoff"],
                "t_target_earliest": private[k]["t_target_earliest"],
                "cards": cards_checked,
            }
        )
    if holds:
        p = OUT / "retrieval-audit-holds.json"
        old = read(p) if p.exists() else {}
        for k, ids_hold in holds.items():
            old[k] = sorted(set(old.get(k, [])) | set(ids_hold))
        write(p, old)
        write(
            OUT / "audit" / ("retrieval-quarantine-" + digest(OUT / "cards.json")[:12] + ".json"), results
        )
    out = {
        "seed": "fulltext-stage1a-20261211-v1",
        "paper_count": len(selection),
        "card_count": sum(len(r["cards"]) for r in results),
        "preprint_strata": dict(Counter(r["preprint_status"] for r in results)),
        "observed_leaks": sum(
            c["identity_similarity_max"] >= 0.90
            or any(
                f
                in (
                    "no_target_id",
                    "reference_to_target",
                    "strict_pre_cut",
                    "no_posthoc_metadata",
                    "no_versioned_pdf_target_hit",
                )
                for f in c["flags"]
            )
            for r in results
            for c in r["cards"]
        ),
        "unresolved": count,
        "available_versioned_pdf_checks": sum(
            c["independent_pdf"]["available"] for r in results for c in r["cards"]
        ),
        "cards_sha256": digest(OUT / "cards.json"),
        "papers": results,
    }
    write(OUT / "audit/retrieval.json", out)
    print("audited papers/cards/holds", len(selection), out["card_count"], count, flush=True)
    return out


def snapshot():
    from .literature import freeze

    for _ in range(8):
        freeze()
        result = audit()
        if result["unresolved"] == result["observed_leaks"] == 0:
            return result
    raise ValueError("snapshot still has quarantined cards after replacement")


def replay():
    import os

    os.environ["FULLTEXT_SNAPSHOT_OFFLINE"] = "1"
    from .literature import freeze
    from ..data import defend_offline

    defend_offline()
    original = read(OUT / "cards.json")
    before = digest(OUT / "cards.json")
    freeze(verify_only=True)
    if before != digest(OUT / "cards.json") or original != read(OUT / "cards.json"):
        raise ValueError("retrieval offline replay differed")
    write(
        OUT / "audit/offline-replay.json",
        {
            "sha256": before,
            "papers": len(original),
            "cards": sum(map(len, original.values())),
            "public_network": False,
            "byte_identical": True,
        },
    )
    print("offline replay", before, flush=True)
    return before
