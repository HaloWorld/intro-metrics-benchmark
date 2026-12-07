"""Code comparable prose fields in historical official reviews, offline by default."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import re
from statistics import mean
from files import DATA, REPORT, ROOT, checked, digest, dump, jsonl, order, read_rows

HIST = DATA / "historical"
PRE = ROOT / "local/historical400"
YEARS = (2022, 2023, 2024, 2025)
# Only the open narrative fields are comparable. Numeric subscales, official
# prompts and meta-reviews would make year or recommendation trivial to infer.
FIELDS = {
    "main review",
    "strength and weaknesses",
    "strengths and weaknesses",
    "strengths",
    "weaknesses",
}
KNOWN = FIELDS | {
    "summary",
    "summary of the paper",
    "summary of the review",
    "correctness",
    "recommendation",
    "rating",
    "confidence",
    "soundness",
    "presentation",
    "contribution",
    "technical novelty and significance",
    "empirical novelty and significance",
    "questions",
    "limitations",
    "flag for ethics review",
    "code of conduct",
    "keywords",
    "reproducibility",
}
THEMES = {
    "prior_art": r"\b(baselines?|prior work|previous (?:work|methods?)|existing (?:work|methods?)|compar(?:ison|ed) (?:with|to)|incremental|novelty)\b",
    "mechanism": r"\b(intuition|rationale|mechanism|motivat(?:ion|ed)|why (?:this|the|does|is)|design choice)\b",
    "support_scope": r"\b(assumptions?|evidence|generaliz\w*|ablation\w*|generalis\w*|statistical(?:ly)?|supports? the claim|limited to)\b",
    "later_checks": r"\b(ablations?|hyperparameters?|standard deviations?|error bars?|random seeds?|appendix|table \d|figure \d)\b",
    "generic_formula": r"\b(well[- ]written|easy to (?:follow|read)|interesting (?:paper|work|idea)|timely (?:topic|problem)|clearly written)\b",
}
CRITICISM = r"\b(lack\w*|unclear|not clear|limited|missing|weak\w*|fail\w*|insufficient|concern\w*|questionable|incremental|not convinc\w*|not compar\w*|no comparison|would (?:be|like)|should (?:also|compare|include|explain))\b"


def narrative(text):
    active = None
    parts = []
    for line in text.splitlines():
        field, colon, rest = line.partition(":")
        field = field.strip().lower().replace("_", " ")
        if colon and field in KNOWN:
            active, line = field, rest
        if active in FIELDS:
            parts.append(line.strip())
    return "\n".join(parts).strip()


def make_history():
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    p = ROOT / "local/seed-work"
    h = read_rows(PRE / "results/papers.jsonl")
    indexed = {
        r["forum_id"]: r
        for r in h
        if r["venue"] == "ICLR"
        and r["year"] in YEARS
        and r["sample_group"] in {"Poster", "Top-5%", "Oral"}
    }
    notes = defaultdict(list)
    by_id = {}
    paper_file = checked(
        p / "arcade-papers.parquet",
        "bb6e165ee152a95d91a7ffa16abc9d4a6effbdfcf59183b3bb819d09171689d1",
    )
    for row in pq.read_table(
        paper_file, columns=["paper_openreview_id", "venue", "paper_decision"]
    ).to_pylist():
        if row["venue"] == "ICLR.cc/2022/Conference" and row["paper_decision"] in {
            "ICLR 2022 Poster",
            "ICLR 2022 Oral",
        }:
            by_id[row["paper_openreview_id"]] = (
                2022,
                row["paper_decision"].split()[-1],
            )
    for key, r in indexed.items():
        by_id[key] = (r["year"], "Poster" if r["sample_group"] == "Poster" else "Oral")
    archive = "https://huggingface.co/datasets/P0u4a/openreview_raw/tree/184da7f10bae9437cf6a5e5e7d2a503242b0a7bb"
    ids = pa.array(list(by_id))
    fields = [
        "venue",
        "forum_id",
        "note_id",
        "note_type",
        "note_replyto",
        "note_signatures",
        "note_readers",
        "note_created",
        "note_text",
    ]
    for src in json.loads((p / "archive-list.json").read_bytes()):
        fp = checked(p / ("raw-" + src["path"].split("/")[-1]), src["lfs"]["oid"])
        for b in pq.ParquetFile(fp).iter_batches(columns=fields, batch_size=8192):
            mask = pc.and_(
                pc.is_in(b.column("forum_id"), value_set=ids),
                pc.is_in(
                    b.column("venue"),
                    value_set=pa.array(
                        [f"ICLR.cc/{y}/Conference" for y in (2022, 2024, 2025)]
                    ),
                ),
            )
            for r in b.filter(mask).to_pylist():
                k = r["forum_id"]
                y, tier = by_id[k]
                if (
                    r["venue"] != f"ICLR.cc/{y}/Conference"
                    or r["note_type"] not in {"review", "official_review"}
                    or r["note_replyto"] != k
                    or "everyone" not in (r["note_readers"] or [])
                    or not any(
                        "reviewer" in v.lower() for v in r["note_signatures"] or []
                    )
                ):
                    continue
                notes[k].append(
                    (
                        r["note_id"],
                        r["note_text"],
                        archive,
                        datetime.fromtimestamp(r["note_created"] / 1000, timezone.utc)
                        .date()
                        .isoformat(),
                    )
                )
    # 2023 uses the curated per-paper archive. Export precisely these historical notes.
    prev = json.loads((PRE / "work/allnotes.json").read_bytes())
    for k, (y, tier) in by_id.items():
        if y == 2023:
            for r in prev[k].values():
                if r["forum"] != k or r["review_venue"] != "ICLR.cc/2023/Conference":
                    raise ValueError("historical note mismatch")
                notes[k].append((r["id"], r["text"], r["archive"], r["date"][:10]))
    rows = []
    frames = {}
    for y in YEARS:
        for tier in ("Poster", "Oral"):
            keys = sorted(
                (
                    k
                    for k in by_id
                    if by_id[k] == (y, tier) and any(narrative(v[1]) for v in notes[k])
                ),
                key=lambda k: order(f"ICLR {y}", k),
            )
            frames[f"{y}-{tier}"] = len(keys)
            for k in keys[:20]:
                for nid, raw, source, date in sorted(notes[k]):
                    body = narrative(raw)
                    if body:
                        rows.append(
                            dict(
                                id=k,
                                year=y,
                                tier=tier,
                                note_id=nid,
                                date=date,
                                source=source,
                                forum_url=f"https://openreview.net/forum?id={k}&noteId={nid}",
                                raw_sha256=digest(raw.encode()),
                                body=body,
                                body_sha256=digest(body.encode()),
                            )
                        )
    if len({r["note_id"] for r in rows}) != len(rows):
        raise ValueError("duplicate review")
    jsonl(HIST / "reviews.jsonl.gz", rows)
    dump(
        HIST / "sampling.json",
        dict(
            source_frames=frames,
            max_papers_per_year_tier=20,
            years=list(YEARS),
            unit="paper",
            n=len(rows),
        ),
    )
    anchors = [
        r
        for r in read_rows(PRE / "results/verified-pairs.jsonl")
        if r["venue"] == "ICLR" and r["year"] in YEARS
    ]
    context = {
        r["forum_id"]: r
        for r in read_rows(PRE / "results/verified-introduction-context.jsonl")
    }
    earliest = json.loads((PRE / "work/fed-meta-120.json").read_bytes())
    for case in anchors:
        key = case["forum_id"]
        intro = case["introduction"]
        review = case["review"]
        segment = next(
            v["text"]
            for v in context[key]["segments"]
            if v["index"] == intro["segment_index"]
        )
        note = prev[key][review["note_id"]]["text"]
        if review["field"] != "archived note text":
            source = next(
                v
                for v in earliest[key].values()
                if isinstance(v, dict) and v.get("id") == review["note_id"]
            )
            note = source["content"][review["field"]]
        for obj, source, sha in [
            (intro, segment, "segment_sha256"),
            (review, note, "field_sha256"),
        ]:
            if (
                digest(source.encode()) != obj[sha]
                or source[obj["start"] : obj["end"]] != obj["excerpt"]
            ):
                raise ValueError(
                    "historical quote failed exact source verification: " + key
                )
        case["introduction_segment"] = segment
        case["review_field"] = note
    jsonl(HIST / "anchored_cases.jsonl.gz", anchors)


def analyze():
    reviews = read_rows(HIST / "reviews.jsonl.gz")
    stats = {}
    by_paper = defaultdict(list)
    for r in reviews:
        if r["year"] not in YEARS or digest(r["body"].encode()) != r["body_sha256"]:
            raise ValueError("unexpected historical input")
        by_paper[(r["year"], r["tier"], r["id"])].append(r)
    evidence = []
    for (y, tier, k), group in by_paper.items():
        hits = Counter()
        complaints = Counter()
        length_control = Counter()
        words = []
        for r in group:
            body = r["body"]
            words.append(len(body.split()))
            spans = list(re.finditer(r"[^.!?\n]+[.!?]*", body))
            for name, pattern in THEMES.items():
                matches = [m for m in spans if re.search(pattern, m[0], re.I)]
                critical = [m for m in matches if re.search(CRITICISM, m[0], re.I)]
                hits[name] += bool(matches)
                complaints[name] += bool(critical)
                length_control[name] += bool(
                    re.search(pattern, " ".join(body.split()[:150]), re.I)
                )
                for m in [critical[0]] if critical else matches[:1]:
                    evidence.append(
                        dict(
                            id=k,
                            note_id=r["note_id"],
                            theme=name,
                            start=m.start(),
                            end=m.end(),
                            critical=bool(critical),
                        )
                    )
        stats.setdefault((y, tier), []).append(
            dict(
                n=len(group),
                length=mean(words),
                mentions={n: hits[n] / len(group) for n in THEMES},
                critical={n: complaints[n] / len(group) for n in THEMES},
                first150={n: length_control[n] / len(group) for n in THEMES},
            )
        )
    summary = {}
    for y in YEARS:
        summary[y] = {}
        for tier in ("Oral", "Poster"):
            rs = stats[y, tier]
            summary[y][tier] = dict(
                papers=len(rs),
                reviews=sum(r["n"] for r in rs),
                mean_words=mean(r["length"] for r in rs),
                **{
                    key: {n: round(mean(r[key][n] for r in rs), 5) for n in THEMES}
                    for key in ("mentions", "critical", "first150")
                },
            )
    jsonl(HIST / "coding.jsonl.gz", evidence)
    dump(REPORT / "review_eras.json", summary)
    print(
        "historical years, papers and official reviews:",
        [
            (
                y,
                sum(z["papers"] for z in a.values()),
                sum(z["reviews"] for z in a.values()),
            )
            for y, a in summary.items()
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from-archives", action="store_true")
    args = p.parse_args()
    if args.from_archives:
        make_history()
    analyze()
