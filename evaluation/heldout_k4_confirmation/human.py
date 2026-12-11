import gzip
from collections import Counter, defaultdict
from statistics import mean

from evaluation.eda_report.data import whitelisted
from evaluation.reliability_audit.cohorts import read, seal
from publication_review.model import canonical, sha

from .protocol import RELEASE, ROOT


def join_reviews(roster, prose, ratings):
    notes = {}
    accepted = defaultdict(list)
    seen = set()
    flags = Counter()
    linked = []
    unavailable = set()
    for r in whitelisted(prose, roster):
        key = (r["blind_id"], r["id"])
        if key in notes:
            raise ValueError("同篇早评 ID 重复")
        if sha(r["text"]) != r["text_sha256"]:
            raise ValueError("早期评语指纹不符")
        notes[key] = (
            r["modified_ms"],
            r["source"],
            r["text_sha256"],
            not r["first_author_reply_ms"]
            or r["modified_ms"] < r["first_author_reply_ms"],
        )
    for r in whitelisted(ratings, roster):
        key = (r["blind_id"], r["note_id"])
        if key in seen:
            raise ValueError("同篇数值核验记录重复")
        seen.add(key)
        ref = notes.get(key)
        if (
            ref is None
            or tuple(r[k] for k in ("modified_ms", "source", "text_sha256")) != ref[:3]
        ):
            flags["unmatched_version"] += 1
            unavailable.add(key[0])
            continue
        if not ref[3]:
            flags["post_reply"] += 1
            unavailable.add(key[0])
            continue
        value = r.get("rating")
        if r["status"] != "verified" or type(value) is not int or not 1 <= value <= 10:
            flags["unverified_or_missing"] += 1
            unavailable.add(key[0])
            continue
        accepted[key[0]].append(value)
        linked.append((*key, *ref[:3], value))
        flags["verified"] += 1
    for ident, _ in notes.keys() - seen:
        flags["unmatched_numeric"] += 1
        unavailable.add(ident)
    rows = {
        i: {
            "n_notes": sum(k[0] == i for k in notes),
            "n_verified": len(accepted[i]),
            "mean": mean(accepted[i]) if accepted[i] else None,
        }
        for i in roster
    }
    return {
        "papers": rows,
        "status": dict(flags),
        "partly_verified_or_unavailable_papers": len(unavailable),
        "matched_version_sha256": sha(canonical(sorted(linked))),
    }


def human_after_seal(work, papers):
    # Caller also checks the complete score lock and raw receipts. No preflight dependency opens human files.
    from publication_review.storage import digest

    lock = read(work / "scores.lock.json")
    if digest((work / "scores.json").read_bytes()) != lock["scores.json"]:
        raise ValueError("先封存评分才能关联早评")
    roster = {p["id"]: p["edition"] for p in papers}
    if len(roster) != 200:
        raise ValueError("需要完整 200 篇 confirmation 白名单")
    numeric = ROOT / "local/sol-v2-study-release/confirmation-human.jsonl.gz"
    with (
        gzip.open(RELEASE / "early-reviews.jsonl.gz", "rb") as a,
        gzip.open(numeric, "rb") as b,
    ):
        out = join_reviews(roster, a, b)
    out["roster_expected_notes"] = sum(p["review_count"] for p in papers)
    out["joined_notes"] = sum(v["n_notes"] for v in out["papers"].values())
    out["roster_note_count_mismatches"] = sum(
        p["review_count"] != out["papers"][p["id"]]["n_notes"] for p in papers
    )
    out["numerical_receipt_sha256"] = digest(numeric.read_bytes())
    seal(work / "early-ratings.json", out)
    return out
