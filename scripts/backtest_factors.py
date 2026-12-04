"""Stage 3. Replay the registered factors on the two development corpora only."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

import numpy as np
from scipy.stats import rankdata

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import alpha_factors as alpha
from pipeline import backtest_stats as stats
from pipeline import corpus, factors, sources

NAMES = list(alpha.REGISTRY)
META = {k: (family, sign) for family, (_, signs) in alpha.FAMILIES.items() for k, sign in signs.items()}
SCOPES = ("content39", "archive41", "criticism43", "all45")
TIERS = {"Top-5%": 3, "Top-25%": 2, "Poster": 1, "Reject": 0}
DEV_TIERS = {"A": 3, "B": 2, "C": 1, "outside": 0}
# Equal hypotheses use a single test (all observed correctness scores come from 2023).
TARGETS = {
    "Y2": {"content39": "binary", "archive41": "binary", "all45": "binary"},
    "Y3": {"rec23": "score", "correctness": "score", "rec_all": "score", "presentation": "score"},
    "Y4": {"tier23": "tier", "tier_all": "tier"},
    "Y5": {"dev_tier": "tier"},
}
STYLE = [
    "family",
    "direction",
    "n",
    "missing",
    "length_r",
    "area_r2",
    "n_latex",
    "n_pdf",
    "route_delta",
    "route_smd",
    "coverage_gap",
    "route_flag",
]
COLUMNS = {
    "Y1": [
        "n",
        "informative",
        "auc",
        "hit1",
        "random1",
        "lift1",
        "hit3",
        "random3",
        "lift3",
        "p_auc",
        "q_auc",
        "p1",
        "q1",
        "p3",
        "q3",
    ],
    "Y2": [
        "n",
        "cases",
        "movable",
        "auc",
        "auc_adj",
        "raw",
        "p_raw",
        "q_raw",
        "ic",
        "p",
        "q",
        "q_global",
    ],
    "Y3": [
        "n",
        "movable",
        "raw",
        "p_raw",
        "q_raw",
        "ic",
        "spread_raw",
        "spread_adj",
        "ci_ic",
        "ci_spread_raw",
        "ci_spread_adj",
        "p",
        "q",
        "q_global",
    ],
    "Y4": [
        "n",
        "movable",
        "raw",
        "p_raw",
        "q_raw",
        "ic",
        "spread_raw",
        "spread_adj",
        "p",
        "q",
        "q_global",
    ],
    "Y5": ["n", "movable", "raw", "p_raw", "q_raw", "ic", "p", "q", "q_global"],
}
SCORE_FIELD = re.compile(
    r"^(recommendation|rating|correctness|presentation):[ \t]*(\d+(?:\.\d+)?)"
    r"(?=[:\s]|$)",
    re.IGNORECASE | re.MULTILINE,
)
for article_family in TARGETS:
    COLUMNS[article_family].extend(["nonmodal_n", "degenerate"])


def keyed(rows, key):
    records = {r[key]: r for r in rows}
    if len(records) != len(rows):
        raise ValueError(f"duplicate {key}")
    return records


def extract_scores(notes, year):
    # Parse only numeric rubric field lines from the edition's official form.
    fields = (
        {"recommendation": "rec", "correctness": "correctness"}
        if year == 2023
        else {"rating": "rec", "presentation": "presentation"}
    )
    values = defaultdict(list)
    for note in notes:
        scores = {}
        for field, value in SCORE_FIELD.findall(note["text"]):
            if key := fields.get(field.lower()):
                if key in scores:
                    raise ValueError(f"duplicate numeric {field} in review {note['id']}")
                scores[key] = float(value)
        for key, value in scores.items():
            values[key].append(value)
    return {k: (fmean(v), len(v)) for k, v in values.items()}


def load_history():
    archive = sources.LOCAL / "historical400"
    inventory = keyed(sources.rows(archive / "results/manuscripts.jsonl"), "forum_id")
    roster = keyed(
        [r for r in sources.rows(archive / "results/papers.jsonl") if r["forum_id"] in inventory],
        "forum_id",
    )
    pairs = keyed(sources.rows(archive / "results/verified-pairs.jsonl"), "forum_id")
    readings = sources.read(sources.DATA / "reports/stage2_summary.json")["readings"]["reviews"]
    anchors = keyed(
        [
            a
            for a in sources.rows(sources.LOCAL / "corpus-historical400/annotations.jsonl")
            if a["judge_provenance"]["source"] == "official_reviewer"
        ],
        "doc_id",
    )
    if not (
        len(inventory) == 132
        and inventory.keys() == roster.keys()
        and anchors.keys()
        == pairs.keys()
        == readings.keys()
        == set(sources.read(sources.DATA / "pilot/reviewer-ids.json"))
    ):
        raise ValueError("registered manuscript IDs or official anchor IDs differ")
    notes = sources.read(archive / "work/allnotes.json")
    scopes = {scope: set() for scope in SCOPES}
    for key, p in pairs.items():
        if (
            p["review"]["note_id"] != anchors[key]["review"]["note_id"]
            or p["review"]["note_id"] not in notes[key]
        ):
            raise ValueError(f"{key}: official review note mismatch")
        criticism = readings[key] not in ("positive", "body_request")
        content = p["feedback"] == "content"
        scopes["all45"].add(key)
        if content:
            scopes["archive41"].add(key)
        if criticism:
            scopes["criticism43"].add(key)
        if content and criticism:
            scopes["content39"].add(key)
    if [len(scopes[k]) for k in SCOPES] != [39, 41, 43, 45]:
        raise ValueError("review label counts changed")
    targets, coverage, missing_rec = {}, defaultdict(lambda: defaultdict(Counter)), []
    for key, paper in roster.items():
        year = paper["year"]
        official = notes[key]
        if (
            set(official) != set(paper["review_note_ids"])
            or not paper["submitted_introduction_verified"]
            or any(
                n["forum"] != key or n["id"] != nid or n["review_venue"] != f"ICLR.cc/{year}/Conference"
                for nid, n in official.items()
            )
        ):
            raise ValueError(f"{key}: official review roster mismatch")
        scores = extract_scores(official.values(), year)
        if year == 2023 and "rec" not in scores:
            missing_rec.append(key)
        for field in ("rec", "correctness", "presentation"):
            count = scores.get(field, (None, 0))[1]
            for cohort in ("all", str(year)):
                coverage[cohort][field].update(
                    papers=1,
                    covered=int(count > 0),
                    complete=int(count == len(official)),
                    notes=len(official),
                    numeric=count,
                )
        t = {k: value for k, (value, _) in scores.items()}
        t["rec_all"] = t.pop("rec", None)
        t["rec23"] = t["rec_all"] if year == 2023 else None
        tier = TIERS[paper["sample_group"]]
        t["tier_all"], t["tier23"] = tier, tier if year == 2023 else None
        for scope in TARGETS["Y2"]:
            t[scope] = int(key in scopes[scope]) if key not in pairs or key in scopes[scope] else None
        targets[key] = t
    return inventory, targets, scopes, anchors, coverage, sorted(missing_rec)


def matrix(inventory, history, anchors):
    dev_ids = set(keyed(sources.rows(sources.DATA / "benchmark/dev.jsonl"), "id"))
    if len(dev_ids) != 120 or dev_ids & inventory.keys():
        raise ValueError("stage 3 universe mismatch")
    rows, qa = [], defaultdict(Counter)
    for universe, root_name, ids in (
        ("dev", "corpus-dev", dev_ids),
        ("historical400", "corpus-historical400", set(inventory)),
    ):
        root = sources.LOCAL / root_name
        # Check the allowlist before opening any bundle.
        docs = keyed(sources.rows(root / "documents.jsonl"), "doc_id")
        if docs.keys() != ids:
            raise ValueError(f"{root_name}: primary documents differ from the registered IDs")
        for directory, doc, meta in factors.primary_bundles(root):
            key = doc["doc_id"]
            ir = sources.read(directory / "ir.json")
            content = sources.read(directory / "content.json")
            manifest = sources.read(directory / "manifest.json")
            if ir["doc_id"] != key or ir["parser_meta"]["content_sha256"] != manifest["content_sha256"]:
                raise ValueError(f"{key}: stale IR")
            if universe == "historical400":
                version = inventory[key]["binary_sha256" if meta["route"] == "pdf_layout" else "sha256"]
                if doc["version_role"] != "submitted" or doc["version_sha256"] != version:
                    raise ValueError(f"{key}: registered manuscript version mismatch")
                if key in anchors and anchors[key]["content_sha256"] != manifest["content_sha256"]:
                    raise ValueError(f"{key}: official anchor from different extraction")
                targets = history[key]
                for group in ("all", "anchored45" if key in anchors else "controls87"):
                    qa[group][meta["qa"]] += 1
                    qa[group][meta["route"]] += 1
                qa["warnings"].update({s.split(":")[0] for s in manifest["qa"]["warnings"]})
            else:
                targets = {"dev_tier": DEV_TIERS[meta["rank"]]}
            results = alpha.evaluate(ir, content)
            body = {b["block_id"] for b in content["blocks"] if b["type"] in ("paragraph", "list_item")}
            sentences = [
                {k: s[k] for k in ("sid", "block_id", "char_span")}
                for s in ir["layer1_structure"]["sentences"]
                if s["block_id"] in body
            ]
            rows.append(
                dict(
                    doc_id=key,
                    universe=universe,
                    **meta,
                    bundle=directory.relative_to(sources.ROOT).as_posix(),
                    content_sha256=manifest["content_sha256"],
                    targets=targets,
                    sentences=sentences,
                    factors={k: r.doc_value for k, r in results.items()},
                    span_scores={k: r.span_scores for k, r in results.items() if r.span_scores},
                )
            )
    return rows, qa


def locations(rows, scopes, anchors):
    # One common randomization per annotated document, including flat factor scores.
    local = defaultdict(dict)
    null_labels = {}
    names = [k for k in NAMES if any(k in r["span_scores"] for r in rows)]
    for r in rows:
        key = r["doc_id"]
        if key in anchors:
            for name in names:
                local[key][name] = stats.locate(
                    r, r["span_scores"].get(name, []), anchors[key], null_labels
                )
    table = {}
    for scope, ids in scopes.items():
        row = {}
        for name in names:
            docs = [local[k][name] for k in sorted(ids) if local[k][name] is not None]
            row[name] = stats.sentence_test(docs)
        for p, q in (("p_auc", "q_auc"), ("p1", "q1"), ("p3", "q3")):
            adjusted = stats.bh({k: row.get(k, {}).get(p) for k in NAMES})
            for k in row:
                row[k][q] = adjusted[k]
        table[scope] = row
    return table


def article_tests(rows):
    tests = {}
    for group in TARGETS.values():
        for target, kind in group.items():
            tests[target] = {k: stats.doc_test(rows, k, target, kind) for k in NAMES}
            for p_key, q_key in (("p_raw", "q_raw"), ("p", "q")):
                qvalues = stats.bh({k: v.get(p_key) for k, v in tests[target].items()})
                for k, q in qvalues.items():
                    tests[target][k][q_key] = q
    all_q = stats.bh({(t, k): v["p"] for t, row in tests.items() for k, v in row.items()})
    for (target, k), q in all_q.items():
        tests[target][k]["q_global"] = q
    return tests


def rank_pool(tests, y1):
    # One vote per target family; nested cohorts cannot add extra votes.
    def key(k):
        def passed(v):
            return v is not None and v < 0.10

        hit = passed(y1["content39"].get(k, {}).get("q3"))
        families = int(hit) + sum(
            any(passed(tests[t][k]["q"]) for t in group) for group in TARGETS.values()
        )
        primary = []
        for targets in (("content39",), ("rec23", "correctness"), ("tier23",), ("dev_tier",)):
            observed = [abs(tests[t][k]["ic"]) for t in targets if tests[t][k]["ic"] is not None]
            primary.append(fmean(observed) if observed else 0.0)
        best = min(
            (r[k]["q_global"] for r in tests.values() if r[k]["q_global"] is not None), default=1.0
        )
        return -families, best, -fmean(primary), k

    return sorted(NAMES, key=key)


def composite(rows, survivors, clusters):
    chosen = []
    for name in NAMES:
        if (
            name in survivors
            and META[name][1]
            and not any(name in g and set(chosen) & set(g) for g in clusters)
        ):
            chosen.append(name)
    if not chosen:
        return dict(members=[], tests={})
    key = "equal_rank"
    for universe in ("dev", "historical400"):
        valid = [
            r
            for r in rows
            if r["universe"] == universe and all(r["factors"][k] is not None for k in chosen)
        ]
        if valid:
            ranks = [
                rankdata([META[k][1] * r["factors"][k] for r in valid]) / len(valid) for k in chosen
            ]
            for r, v in zip(valid, np.mean(ranks, axis=0)):
                r["factors"][key] = v
    result = {
        t: stats.doc_test(rows, key, t, kind) for group in TARGETS.values() for t, kind in group.items()
    }
    return dict(members=chosen, tests=result)


def pack(record, cols):
    return [record.get(k) for k in cols]


def clean(obj):
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (tuple, list)):
        return [clean(v) for v in obj]
    if isinstance(obj, (float, np.floating)):
        return round(float(obj), 6) if np.isfinite(obj) else None
    if isinstance(obj, np.integer):
        return int(obj)
    return obj


def write_tables(path, tables):
    """A column key plus one line per factor per table keeps the checked-in summary browsable."""

    def encode(value):
        return json.dumps(clean(value), ensure_ascii=False, allow_nan=False)

    sections = []
    for title, obj in tables.items():
        if isinstance(obj, dict) and obj:
            body = ",\n".join("    " + encode(k) + ": " + encode(v) for k, v in obj.items())
            sections.append("  " + encode(title) + ": {\n" + body + "\n  }")
        else:
            sections.append("  " + encode(title) + ": " + encode(obj))
    path.write_text("{\n" + ",\n".join(sections) + "\n}\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=sources.DATA / "reports/stage3_backtest.json")
    args = parser.parse_args()
    inventory, history, scopes, anchors, coverage, missing_rec = load_history()
    rows, qa = matrix(inventory, history, anchors)
    corpus.jsonl(sources.LOCAL / "stage3-factors.jsonl", rows)
    y1 = locations(rows, scopes, anchors)
    tests = article_tests(rows)
    exposures = {
        k: dict(family=META[k][0], direction=META[k][1], **stats.style(rows, k)) for k in NAMES
    }
    corr, clusters = stats.redundancy(rows, NAMES)
    ranking = rank_pool(tests, y1)
    survivors = {
        k: [t for t in tests if (q := tests[t][k]["q_global"]) is not None and q < 0.10]
        for k in ranking
        if not exposures[k]["route_flag"]
    }
    survivors = {k: ts for k, ts in survivors.items() if ts}
    table = dict(
        protocol=dict(
            seed=stats.SEED,
            permutations=stats.DRAWS,
            bootstrap=stats.DRAWS,
            risks=[*stats.RISKS, "log_words"],
            bh_pool=len(NAMES),
            global_pool=len(NAMES) * len(tests),
            route_smd_limit=0.8,
            route_missing_gap_limit=0.25,
        ),
        corpus=qa,
        score_coverage=coverage,
        missing_rec23=missing_rec,
        score_aliases={"all_correctness": "correctness (2023 only)", "presentation23": "unavailable"},
        columns={"style": STYLE, **COLUMNS},
        endpoints={"Y1": SCOPES, **{k: list(v) for k, v in TARGETS.items()}},
        ranking=ranking,
        style={k: pack(exposures[k], STYLE) for k in ranking},
    )
    table["Y1"] = {
        k: [pack(y1[s][k], COLUMNS["Y1"]) for s in SCOPES] for k in ranking if k in y1["all45"]
    }
    for group, targets in TARGETS.items():
        table[group] = {k: [pack(tests[t][k], COLUMNS[group]) for t in targets] for k in ranking}
    table.update(
        correlation_order=NAMES,
        spearman={k: row for k, row in zip(NAMES, corr)},
        clusters=clusters,
        survivors=survivors,
        composite=composite(rows, survivors, clusters),
    )
    path = args.output
    write_tables(path, table)
    print(
        f"{len(rows)} papers; {len(NAMES)} factors; {len(tests)} article endpoints; {len(survivors)} survivors. {path}"
    )


if __name__ == "__main__":
    main()
