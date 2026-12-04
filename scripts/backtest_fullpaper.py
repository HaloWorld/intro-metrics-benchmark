"""Stage 5 offline reference folds, full evaluation, masked PDF audit and unmasking."""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import (
    fullpaper as fp,
    fullpaper_protocol as spec,
    fullpaper_stats as metrics,
    fulltext,
    sentence_alpha as alpha,
    sentence_oof as oof,
    sentence_semantics as sem,
    sources,
)
from scripts import backtest_factors as stage3, stage5_collect as scoring

REPORT = sources.DATA / "reports/stage5_backtest.json"
OFFLINE = sources.LOCAL / "stage5-reference-folds.json"
HISTORY = sources.LOCAL / "stage5-historical.json"
BLIND = sources.LOCAL / "stage5-blind.jsonl"
KEY = sources.LOCAL / "stage5-blind-key.json"
INPUT_AUDIT = sources.LOCAL / "stage5-input-audit.json"
BASES = (oof.PAIR, "C_rank")


def write_json(path, value):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    tmp.replace(path)


def design(rows):
    # Only the offline evaluator opens previous cohort labels and anchor coordinates.
    matrix = {
        r["doc_id"]: r
        for r in sources.rows(sources.LOCAL / "stage3-factors.jsonl")
        if r["universe"] == "historical400"
    }
    if rows.keys() != matrix.keys() or any(
        r["content_sha256"] != matrix[k]["content_sha256"] for k, r in rows.items()
    ):
        raise ValueError("historical design differs from the frozen IR")
    anchors = {
        r["doc_id"]: oof.labels_for(rows[r["doc_id"]], r)
        for r in sources.rows(sources.LOCAL / "corpus-historical400/annotations.jsonl")
        if r["judge_provenance"]["source"] == "official_reviewer"
    }
    categories = sources.read(sources.DATA / "reports/stage2_summary.json")["readings"]["reviews"]
    scopes = dict(
        content39=sorted(k for k, r in matrix.items() if r["targets"]["content39"] == 1),
        criticism43=sorted(
            k for k, v in categories.items() if v not in {"positive", "body_request"}
        ),
    )
    controls = sorted(k for k, r in matrix.items() if r["targets"]["content39"] == 0)
    if (
        set(categories) != anchors.keys()
        or set(controls) & anchors.keys()
        or [len(scopes["content39"]), len(scopes["criticism43"]), len(controls)] != [39, 43, 87]
    ):
        raise ValueError("historical cohorts changed")
    return scopes, controls, anchors


def inputs(rows, labels, predictions=None):
    clean = {k: fp.clean_scores(r) for k, r in rows.items()}
    if predictions is None:
        fixed = {
            spec.ARMS[0]: clean,
            oof.PAIR: {
                k: np.add(r["scores"][alpha.USC], r["scores"][alpha.LONG]) for k, r in rows.items()
            },
        }
        columns = {
            k: dict(
                x=np.column_stack([r["scores"][c] for c in oof.feature_sets()["C"]]),
                y=labels.get(k),
            )
            for k, r in rows.items()
        }
        return columns, fixed, {"C_rank": "rank"}
    intro, severity, columns = {}, {}, {}
    for k, r in rows.items():
        ranks = {v["sid"]: v["risk_score"] for v in predictions[k]["ranking"]}
        verified = predictions[k]["verified"]
        sids = [s["sid"] for s in r["sentences"]]
        intro[k] = np.array([ranks.get(s, 0.0) for s in sids])
        severity[k] = np.array([verified[s]["severity"] if s in verified else 0 for s in sids])
        columns[k] = dict(x=np.column_stack([clean[k], intro[k], severity[k]]), y=labels.get(k))
    return (
        columns,
        dict(zip(spec.ARMS[1:3], (intro, severity), strict=True)),
        {"Hybrid_clean_rank": "rank", "Hybrid_clean_logit": "logit"},
    )


def public_report(report):
    tmp = REPORT.with_suffix(".partial")
    stage3.write_tables(tmp, report)
    tmp.replace(REPORT)


def source_audit(dev):
    path = sources.LOCAL / "stage5-source-audit.json"
    if path.exists():
        return sources.read(path)
    result = {}
    for cohort, keys in (("historical400", sorted(fulltext.roster("historical400"))), ("dev", dev)):
        sizes, times = [], []
        registered = fulltext.roster(cohort)
        for key in keys:
            before = perf_counter()
            chunks = fulltext.read_body(cohort, key)
            fulltext.BodyIndex(chunks)
            times.append(1000 * (perf_counter() - before))
            sizes.append(len(chunks))
        result[cohort] = dict(
            n=len(keys),
            references_found=len(keys),
            source_kinds=dict(Counter(registered[k].kind for k in keys)),
            chunk_count=sum(sizes),
            median_chunks=float(np.median(sizes)),
            min_chunks=min(sizes),
            ms_p50_p95=np.percentile(times, [50, 95]).tolist(),
        )
    write_json(path, result)
    return result


def reference_folds():
    if OFFLINE.exists():
        return sources.read(OFFLINE)
    rows = fp.ir_rows("historical400")
    scopes, controls, labels = design(rows)
    columns, fixed, fitted = inputs(rows, labels)
    saved = {"tables": {}, "raw": {}}
    for scope, keys in scopes.items():
        tables, raw = metrics.evaluate(
            keys, controls if scope == "content39" else [], rows, columns, fixed, fitted, labels
        )
        saved["tables"][scope] = tables
        saved["raw"][scope] = {name: np.asarray(values).tolist() for name, values in raw.items()}
    old = sources.read(sources.DATA / "reports/stage4_backtest.json")
    for name in BASES:
        before = old["oof"]["C_rank"] if name == "C_rank" else old["content39"][oof.PAIR]
        for m in ("auc", "hit1", "hit3", "hit5"):
            if abs(saved["tables"]["content39"][name][m] - before[m]) > 1e-6:
                raise ValueError("frozen reference does not reproduce")
    write_json(OFFLINE, saved)
    return saved


def initial_report(offline):
    old = sources.read(sources.DATA / "reports/stage4_backtest.json")
    dev = spec.draw_dev(set(fulltext.roster("dev")) - fp.SEEN)
    old_draw = set(
        random.Random(oof.stats.SEED).sample(sorted(set(fulltext.roster("dev")) - fp.SEEN), 20)
    )
    raw = offline["raw"]["content39"]
    pairs = oof.paired({"IR_clean": raw["IR_clean"]}, {k: raw[k] for k in BASES})
    for p in pairs:
        p["p_holm"] = None  # The preregistered 20-comparison family is still incomplete.
    return dict(
        status="offline_only",
        extraction=source_audit(dev),
        protocol=dict(
            freeze_commit="7e98650",
            body_schema_revision="be02ccd",
            model=spec.MODEL,
            reasoning=spec.EFFORT,
            permutations=oof.PAIRED_DRAWS,
            holm_family=20,
            dev_draw_seed=spec.DRAW_SEED,
            alert_thresholds=spec.THRESHOLDS,
            features=spec.CLEAN,
        ),
        corpus=dict(
            historical=132,
            content39=39,
            criticism43=43,
            controls87=87,
            dev_unseen=112,
            dev_draw=dev,
            stage4_overlap=sorted(set(dev) & old_draw),
        ),
        content39=offline["tables"]["content39"],
        criticism43=offline["tables"]["criticism43"],
        stage4_llm_intro={k: old["content39"][k]["hit3"] for k in sem.LLM},
        paired=pairs,
        selected_for_dev=None,
        dev_audit=None,
    )


def historical():
    if HISTORY.exists():
        return sources.read(HISTORY)
    reference = reference_folds()
    report = initial_report(reference)
    rows = fp.ir_rows("historical400")
    scopes, controls, labels = design(rows)
    cache = scoring.Cache()
    predictions = scoring.collect("historical400", sorted(rows), rows, cache)
    report["protocol"]["original_body_format_ids"] = sorted(
        k
        for (cohort, k, arm), entry in cache.rows.items()
        if cohort == "historical400" and arm == "verify" and entry.get("format_version", 1) == 1
    )
    report["protocol"]["earlier_caption_inputs"] = sorted(
        k
        for (cohort, k, arm), entry in cache.rows.items()
        if cohort == "historical400"
        and arm == "intro"
        and not entry.get("caption_scope")
        and fp.manuscript(cohort, rows[k], page_only_captions=True)[0]["captions"]
        != fp.manuscript(cohort, rows[k])[0]["captions"]
    )
    affected = set(report["protocol"]["original_body_format_ids"]) | set(
        report["protocol"]["earlier_caption_inputs"]
    )
    report["protocol"]["format_or_caption_overlap"] = {
        name: len(affected.intersection(keys))
        for name, keys in {**scopes, "controls87": controls}.items()
    }
    columns, fixed, fitted = inputs(rows, labels, predictions)
    report["pool"] = {}
    for scope, keys in scopes.items():
        tables, raw = metrics.evaluate(
            keys, controls if scope == "content39" else [], rows, columns, fixed, fitted, labels
        )
        report[scope].update(tables)
        report["pool"][scope] = metrics.pool_summary(keys, predictions, rows, labels)
        if scope == "content39":
            raw.update(reference["raw"][scope])
            report["paired"] = oof.paired(
                {k: raw[k] for k in spec.ARMS}, {k: raw[k] for k in BASES}
            )
    report["pool"]["all132_sizes"] = dict(Counter(len(v["verified"]) for v in predictions.values()))
    report["selective"] = metrics.selective(
        scopes["content39"], controls, rows, predictions, labels
    )

    def best(names):
        return max(
            names, key=lambda n: (report["content39"][n]["hit3"], report["content39"][n]["auc"])
        )

    report.update(
        status="historical_complete",
        best_overall=best(spec.ARMS),
        selected_for_dev=best(spec.FULL_ARMS),
    )
    report["api"] = api_counts(cache)
    write_json(HISTORY, report)
    public_report(report)
    return report


def api_counts(cache):
    summary = {}
    for cohort in ("historical400", "dev"):
        for arm in ("intro", "verify"):
            entries = [r for r in cache.rows.values() if r["arm"] == arm and r["cohort"] == cohort]
            usage = [r["usage"] for r in entries if "result" in r]
            tokens = [u["input_tokens"] for u in usage]
            summary[cohort + "_" + arm] = dict(
                completed=len(usage),
                attempts=sum(r["attempts"] for r in entries),
                input_tokens=sum(tokens),
                output_tokens=sum(u["output_tokens"] for u in usage),
                input_p50=float(np.median(tokens)) if tokens else None,
                input_p95=float(np.percentile(tokens, 95)) if tokens else None,
            )
            if arm == "intro":
                ranks = [
                    [v["risk_score"] for v in r["result"]["ranking"]]
                    for r in entries
                    if "result" in r
                ]
                summary[cohort + "_" + arm].update(
                    unsorted_lists=sum(v != sorted(v, reverse=True) for v in ranks),
                    lists_with_ties=sum(len(set(v)) < len(v) for v in ranks),
                    lists_with_repeated_ids=sum(
                        len({v["sid"] for v in r["result"]["ranking"]})
                        != len(r["result"]["ranking"])
                        for r in entries
                        if "result" in r
                    ),
                )
            else:
                summary[cohort + "_" + arm]["wire_formats"] = dict(
                    Counter(str(r.get("format_version", 1)) for r in entries if "result" in r)
                )
        both = [
            r["usage"]["input_tokens"] + cache.rows[cohort, k, "verify"]["usage"]["input_tokens"]
            for (c, k, arm), r in cache.rows.items()
            if c == cohort
            and arm == "intro"
            and "usage" in r
            and "usage" in cache.rows.get((cohort, k, "verify"), {})
        ]
        if both:
            summary[cohort + "_combined_input"] = dict(
                n=len(both),
                p50=float(np.median(both)),
                p95=float(np.percentile(both, 95)),
                min=min(both),
                max=max(both),
                within_3000_6000=sum(3000 <= t <= 6000 for t in both),
            )
    return summary


def blind():
    history = historical()
    hist, dev = fp.ir_rows("historical400"), fp.ir_rows("dev")
    sample = spec.draw_dev(dev)
    dev = {k: dev[k] for k in sample}
    scopes, _, labels = design(hist)
    main = scopes["content39"]
    cache = scoring.Cache()
    hist_pred = scoring.collect("historical400", sorted(hist), hist, cache)
    dev_pred = scoring.collect("dev", sample, dev, cache)
    write_json(
        INPUT_AUDIT,
        {
            cohort: {
                k: v["archived_metadata_inputs"]
                for k, v in predicted.items()
                if v["archived_metadata_inputs"]
            }
            for cohort, predicted in (("historical400", hist_pred), ("dev", dev_pred))
        },
    )
    # Local author-facing output resolves every model citation back to the original excerpt.
    evidence = sources.LOCAL / "stage5-verified.jsonl"
    tmp = evidence.with_suffix(".partial")
    with tmp.open("w") as out:
        for cohort, predicted in (("historical400", hist_pred), ("dev", dev_pred)):
            for k, result in predicted.items():
                out.write(
                    json.dumps(dict(cohort=cohort, doc_id=k, **result), ensure_ascii=False) + "\n"
                )
    tmp.replace(evidence)
    rows, predictions = {**hist, **dev}, {**hist_pred, **dev_pred}
    sel = history["selected_for_dev"]
    cols, fixed, fitted = inputs(rows, labels, predictions)

    def fit(columns, method):
        return oof.predict(
            [columns[k] for k in main],
            [columns[k] for k in sample],
            list(range(columns[main[0]]["x"].shape[1])),
        )[method]

    selected = [fixed[sel][k] for k in sample] if sel in fixed else fit(cols, fitted[sel])
    ccols, _, _ = inputs(rows, labels)
    baseline = fit(ccols, "rank")
    prior_path = sources.LOCAL / "stage4-dev-top1.json"
    prior = sources.read(prior_path) if prior_path.exists() else None
    keys, packets = {}, {}
    for k, new, old in zip(sample, selected, baseline, strict=True):
        ids = [s["sid"] for s in dev[k]["sentences"]]
        a, b = [
            fp.top_ids(k, ids, dict(zip(ids, score, strict=True)), 1)[0] for score in (new, old)
        ]
        if prior and prior[k]["sid"] != b:
            raise ValueError("prior C_rank top choice did not reproduce")
        verdict = dev_pred[k]["verified"].get(a, {})
        keys[k] = dict(
            stage5=a, stage4=b, severity=verdict.get("severity", 0), verdict=verdict.get("verdict")
        )
        pdf = fulltext.roster("dev")[k]
        sources.check_source(pdf.path, pdf.sha)
        ir = sources.read(sources.ROOT / dev[k]["bundle"] / "ir.json")
        for s in ir["layer1_structure"]["sentences"]:
            if s["sid"] in (a, b):
                packets[k, s["sid"]] = dict(
                    doc_id=k,
                    sid=s["sid"],
                    text=s["text"],
                    pdf=str(pdf.path.relative_to(sources.ROOT)),
                    pdf_sha256=pdf.sha,
                    block_id=s["block_id"],
                    char_span=s["char_span"],
                    source_pages=sorted({r["page"] for r in s["source_spans"] if r.get("page")}),
                )
    masked = [packets[k] for k in sorted(packets)]
    random.Random(spec.BLIND_SEED).shuffle(masked)
    for i, p in enumerate(masked, 1):
        p["blind_id"] = i
    BLIND.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in masked))
    write_json(KEY, keys)
    print(f"{len(sample)} pairs; {len(masked)} unique masked candidates ready.", flush=True)


def record(path):
    packets, notes = sources.rows(BLIND), sources.read(path)
    keys = sources.read(KEY)
    if len(notes) != len(packets) or len(keys) != 30:
        raise ValueError("incomplete paired audit")
    keyed_notes = {n["blind_id"]: n for n in notes}
    audit, judged = [], {}
    for p in packets:
        n = keyed_notes[p["blind_id"]]
        if (
            n["doc_id"] != p["doc_id"]
            or n["sid"] != p["sid"]
            or type(n["useful"]) is not bool
            or type(n["page"]) is not int
            or n["page"] <= 0
            or not n["reason"].strip()
        ):
            raise ValueError("masked judgment mismatch")
        if not (
            isinstance(n["body_pages"], list)
            and all(type(i) is int and i > 0 for i in n["body_pages"])
        ):
            raise ValueError("invalid PDF evidence pages")
        import pymupdf

        src = fulltext.roster("dev")[p["doc_id"]]
        sources.check_source(src.path, p["pdf_sha256"])
        with pymupdf.open(src.path) as pdf:
            if max([n["page"], *n["body_pages"]]) > len(pdf):
                raise ValueError("judgment outside original PDF")
        judged[p["doc_id"], p["sid"]] = n
        audit.append(
            {
                **n,
                "block_id": p["block_id"],
                "char_span": p["char_span"],
                "pdf_sha256": p["pdf_sha256"],
            }
        )
    report = historical()
    pairs = []
    old = set(report["corpus"]["stage4_overlap"])
    for k, v in keys.items():
        pair = dict(doc_id=k, **v, stage4_seen=k in old)
        for source in ("stage5", "stage4"):
            n = judged[k, v[source]]
            pair[source + "_useful"], pair[source + "_blind_id"] = n["useful"], n["blind_id"]
        pairs.append(pair)
    report["dev_audit"] = dict(
        all30=metrics.paired_audit(pairs),
        new22=metrics.paired_audit([p for p in pairs if not p["stage4_seen"]]),
        old8=metrics.paired_audit([p for p in pairs if p["stage4_seen"]]),
        pairs=pairs,
        judgments=audit,
    )
    flagged = sources.read(INPUT_AUDIT)
    report["protocol"]["archived_metadata_inputs"] = flagged
    clean = [p for p in pairs if p["doc_id"] not in flagged["dev"]]
    if 0 < len(clean) < len(pairs):
        report["dev_audit"]["excluding_archived_metadata"] = metrics.paired_audit(clean)
    report.update(status="complete", api=api_counts(scoring.Cache()))
    public_report(report)
    print("Paired original-PDF judgments and both alert denominators recorded.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="phase", required=True)
    for name in ("offline", "historical", "blind"):
        sub.add_parser(name)
    sub.add_parser("record").add_argument("judgments", type=Path)
    args = p.parse_args()
    if args.phase == "offline":
        if not HISTORY.exists():
            public_report(initial_report(reference_folds()))
    elif args.phase == "historical":
        historical()
    elif args.phase == "blind":
        blind()
    else:
        record(args.judgments)
