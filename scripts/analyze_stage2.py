"""Summarize Stage 2 primary extractions and draw the frozen sentence audit."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
from statistics import quantiles
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import sources, corpus

SEED = 20261203
SEEN = set(
    "A07-2023 A01-2025 A01-2024 A01-2023 A08-2025 A08-2023 B07-2024 B08-2024".split()
)
RANKS = ("A", "B", "C", "outside")


def strata(rows, field, levels):
    return {str(l): [r for r in rows if r[field] == l] for l in levels}


def sample_audit(rows):
    pools = defaultdict(list)
    for r in rows:
        if r["doc_id"] in SEEN:
            continue
        cues = {
            e["sid"]
            for e in r["evidence"]
            if e["kind"] in ("comparison_cue", "comparator")
        }
        triggers = {e["sid"] for e in r["evidence"] if e.get("prompt")}
        for e in r["evidence"]:
            if e["kind"] == "sentence" and e["sid"] in cues:
                pools[e["sid"] in triggers].append(e)
    rng = random.Random(SEED)
    sample = []
    for prompt, limit in ((True, 25), (False, 15)):
        pool = sorted(pools[prompt], key=lambda e: (e["doc_id"], e["sid"]))
        sample.extend(
            dict(e, prompt=prompt) for e in rng.sample(pool, min(limit, len(pool)))
        )
    rng.shuffle(sample)
    return sample, {str(flag): len(pools[flag]) for flag in (True, False)}


def trigger_counts(rows):
    return [
        len(rows),
        sum(r["factors"]["prompts"] > 0 for r in rows),
        sum(r["factors"]["prompts"] for r in rows),
        sum(r["factors"]["sentences"] for r in rows),
    ]


def distribution(rows, keys):
    out = []
    for k in keys:
        x = [float(r["factors"][k]) for r in rows if r["factors"][k] is not None]
        if not x:
            out.append([0, None, None, None])
            continue
        q1, mid, q3 = (
            quantiles(x, n=4, method="inclusive") if len(x) > 1 else [x[0]] * 3
        )
        out.append([len(x), *[round(v, 4) for v in (q1, mid, q3)]])
    return out


def rank_effect(rows, key):
    """Rank averages after centering within area/year, randomized within that cell."""
    cells, areas = defaultdict(list), defaultdict(list)
    values = []
    for r in rows:
        v = r["factors"][key]
        if v is not None:
            cells[r["area"], r["year"]].append((v, RANKS.index(r["rank"])))
            areas[r["area"]].append(v)
            values.append(v)
    if len(values) < 2:
        return [len(values), None, None, None]
    avg = sum(values) / len(values)
    total = sum((v - avg) ** 2 for v in values)
    area_ss = sum(len(v) * (sum(v) / len(v) - avg) ** 2 for v in areas.values())
    residuals, labels = [], []
    for cell in cells.values():
        mean = sum(v for v, _ in cell) / len(cell)
        residuals.append([v - mean for v, _ in cell])
        labels.append([i for _, i in cell])
    within = sum(v * v for vv in residuals for v in vv)
    sizes = Counter(i for lab in labels for i in lab)

    def ss():
        sums = [0.0] * 4
        for vector, lab in zip(residuals, labels):
            for v, i in zip(vector, lab):
                sums[i] += v
        return sum(sums[i] ** 2 / n for i, n in sizes.items())

    if not within:
        return [len(values), round(area_ss / total, 4) if total else None, None, None]
    observed = ss()
    rng = random.Random(SEED)
    ge = 1
    for _ in range(999):
        for lab in labels:
            rng.shuffle(lab)
        ge += ss() >= observed - 1e-12
    return [
        len(values),
        round(area_ss / total, 4),
        round(observed / within, 4),
        ge / 1000,
    ]


def fallback_class(reason):
    if "EOFError" in reason or "ReadError" in reason:
        return "source_archive_incomplete"
    if "TimeoutExpired" in reason:
        return "compile_timeout"
    if "CalledProcessError" in reason:
        return "compiler_exit"
    if "unsupported asset number" in reason:
        return "asset_number"
    if "no <section>" in reason:
        return "intro_section_missing"
    if "No main .tex" in reason:
        return "no_main_tex"
    if "HTTPError" in reason or "URLError" in reason or ".tar.gz" in reason:
        return "source_unavailable"
    return reason.split(":")[0]


def run_counts(root, registered):
    counts = {
        k: Counter()
        for k in ("routes", "qa", "warnings", "fallbacks", "ingest_failures")
    }
    docs = sources.rows(root / "documents.jsonl")
    missing = set(registered) - {r["doc_id"] for r in docs}
    failures = (
        sources.rows(root / "failures.jsonl")
        if (root / "failures.jsonl").exists()
        else []
    )
    for f in failures:
        if f["doc_id"] in missing and f["stage"] == "ingest":
            kind = (
                "anchor" if "annotation has" in f["error"] else f["error"].split(":")[0]
            )
            counts["ingest_failures"][f["doc_id"]] = kind
    fallback_docs = defaultdict(list)
    ir_count = 0
    for r in docs:
        e = next(
            x
            for x in r["extractions"]
            if x["extraction_id"] == r["primary_extraction_id"]
        )
        m = sources.read(root / e["bundle_dir"] / "manifest.json")
        ir_count += (root / e["bundle_dir"] / "ir.json").is_file()
        counts["routes"][e["route"]] += 1
        counts["qa"][e["qa_status"]] += 1
        counts["warnings"].update(
            {w.split(":")[0].split(";")[0] for w in m["qa"]["warnings"]}
        )
        if m.get("fallback"):
            reason = fallback_class(m["fallback"]["reason"])
            counts["fallbacks"][reason] += 1
            fallback_docs[reason].append(r["doc_id"])
    official = sum(
        n["judge_provenance"]["source"] == "official_reviewer"
        for n in sources.rows(root / "annotations.jsonl")
    )
    return dict(
        registered=len(registered),
        bundled=len(docs),
        primary_ir=ir_count,
        official_anchors=official,
        fallback_docs=dict(fallback_docs),
        **counts,
    )


def write_summary(path, summary):
    # Keep group rows on one line so readers can compare the same statistic across groups.
    def dump(value):
        return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)

    fields = []
    for k, val in summary.items():
        v = dump(val)
        if isinstance(val, dict):
            v = (
                "{\n"
                + ",\n".join("    " + dump(a) + ": " + dump(b) for a, b in sorted(val.items()))
                + "\n  }"
            )
        fields.append("  " + dump(k) + ": " + v)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{\n" + ",\n".join(fields) + "\n}\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--factors", type=Path, default=sources.LOCAL / "stage2-factors.jsonl"
    )
    p.add_argument("--dev", type=Path, default=sources.LOCAL / "corpus-dev")
    p.add_argument(
        "--review", type=Path, default=sources.LOCAL / "corpus-reviewer-grounded"
    )
    p.add_argument(
        "--before", type=Path, help="directory containing before-dev and before-review"
    )
    p.add_argument(
        "--labels",
        type=Path,
        help="hand readings, or an earlier summary containing them",
    )
    p.add_argument("--output", type=Path, default=sources.LOCAL / "stage2/summary.json")
    args = p.parse_args()
    dev_manifest = sources.rows(sources.DATA / "benchmark/dev.jsonl")
    dev_ids = {r["id"] for r in dev_manifest}
    review_ids = set(sources.read(sources.DATA / "pilot/reviewer-ids.json"))
    catalog = sources.read(sources.DATA / "benchmark/sampling/venues.json")
    areas = catalog["areas"]
    data = sources.rows(args.factors)
    if (
        len(data) != len(dev_ids | review_ids)
        or {r["doc_id"] for r in data} != dev_ids | review_ids
    ):
        raise ValueError(
            "factor rows must cover the two registered groups exactly once"
        )
    dev = [r for r in data if r["doc_id"] in dev_ids]
    review = [r for r in data if r["doc_id"] in review_ids]
    unseen = [r for r in dev if r["doc_id"] not in SEEN]
    sample, pools = sample_audit(unseen)
    work = sources.LOCAL / "stage2"
    work.mkdir(parents=True, exist_ok=True)
    corpus.jsonl(work / "audit-sample.jsonl", sample)
    notes = sources.rows(args.review / "annotations.jsonl")
    by_id = {r["doc_id"]: r for r in review}
    reviews = []
    for note in notes:
        if note["judge_provenance"]["source"] != "official_reviewer":
            continue
        bid = note["block_id"]
        lo, hi = note["char_span"]
        evidence = [
            e
            for e in by_id[note["doc_id"]]["evidence"]
            if e["block_id"] == bid
            and e["char_span"][0] < hi
            and lo < e["char_span"][1]
        ]
        reviews.append(
            dict(
                doc_id=note["doc_id"],
                note_id=note["review"]["note_id"],
                block_id=bid,
                char_span=[lo, hi],
                review=note["review"]["excerpt"],
                quote=note["surface"],
                signals=sorted(
                    {e["kind"] for e in evidence}
                    | ({"prompt"} if any(e.get("prompt") for e in evidence) else set())
                ),
            )
        )
    if {r["doc_id"] for r in reviews} != review_ids or len(reviews) != len(review_ids):
        raise ValueError("an official review anchor is missing or duplicated")
    corpus.jsonl(work / "review-alignment.jsonl", reviews)
    keys = list(dev[0]["factors"])
    summary = dict(
        seed=SEED,
        excluded=sorted(SEEN),
        factor_order=keys,
        distribution_columns=["valid_n", "p25", "median", "p75"],
        effects_columns=[
            "valid_n",
            "area_fraction",
            "tier_fraction_after_area_year",
            "permutation_p",
        ],
        trigger_columns=[
            "papers",
            "papers_prompted",
            "prompt_predicates",
            "prose_sentences",
        ],
        dev_by_rank={
            g: distribution(v, keys) for g, v in strata(dev, "rank", RANKS).items()
        },
        dev_by_area={
            g: distribution(v, keys) for g, v in strata(dev, "area", areas).items()
        },
        dev_effects={k: rank_effect(dev, k) for k in keys},
        audit_pool=pools,
    )
    # Benjamini-Hochberg across all measured tier contrasts in the panel.
    pvals = sorted(
        (v[3], k) for k, v in summary["dev_effects"].items() if v[3] is not None
    )
    q = 1.0
    summary["tier_q"] = {}
    for i, (pval, k) in reversed(list(enumerate(pvals, 1))):
        q = min(q, pval * len(pvals) / i)
        summary["tier_q"][k] = round(q, 4)
    summary["dev_by_route"] = {
        route: distribution(v, keys)
        for route, v in strata(dev, "route", sorted({r["route"] for r in dev})).items()
    }
    summary["sensitivity"] = {
        name: {
            k: rank_effect(group, k)
            for k in ("words", "sentences", "inline_math_per_1k")
        }
        for name, group in (
            ("pdf", [r for r in dev if r["route"] == "pdf_layout"]),
            ("qa_pass", [r for r in dev if r["qa"] == "pass"]),
        )
    }
    for label, rows in (("unseen_dev", unseen), ("reviewer_grounded", review)):
        summary[label] = {
            k: trigger_counts(v)
            for k, v in {
                "all": rows,
                **strata(rows, "rank", RANKS),
                **strata(rows, "area", areas),
            }.items()
        }
    summary["runs"] = {}
    for name, root, ids in (
        ("dev", args.dev, dev_ids),
        ("review", args.review, review_ids),
    ):
        summary["runs"][name] = run_counts(root, ids)
        if args.before:
            summary["runs"]["before_" + name] = run_counts(
                args.before / ("before-" + name), ids
            )
    if args.labels:
        labels = sources.read(args.labels)
        labels = labels.get("readings", labels)
        sampled = {r["doc_id"] + "/" + r["sid"]: r["prompt"] for r in sample}
        if set(labels["audit"]) != set(sampled) or set(labels["reviews"]) != review_ids:
            raise ValueError(
                "hand readings do not match the frozen audit or review set"
            )
        summary["readings"] = labels
        summary["audit_labels"] = dict(
            Counter(
                ("prompt/" if sampled[k] else "no_prompt/") + v
                for k, v in labels["audit"].items()
            )
        )
        sentence_hits = summary["audit_labels"].get("prompt/needs_opponent", 0)
        summary["audit_precision"] = {
            "prompt_sentences_reviewed": sum(sampled.values()),
            "sentences_needing_a_prompt": sentence_hits,
            "correctly_targeted_prompts": sentence_hits
            - len(labels["wrong_predicate"]),
            "sampled_silent_cues": len(sampled) - sum(sampled.values()),
            "sampled_silent_misses": summary["audit_labels"].get(
                "no_prompt/needs_opponent", 0
            ),
        }
        aligned = defaultdict(Counter)
        for note in reviews:
            group = labels["reviews"][note["doc_id"]]
            aligned[group]["papers"] += 1
            aligned[group].update(note["signals"])
        summary["review_overlap"] = dict(aligned)
    write_summary(args.output, summary)


if __name__ == "__main__":
    main()
