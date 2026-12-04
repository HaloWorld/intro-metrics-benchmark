"""Offline Stage 5B forensic comparisons, masked PDF selection and locked-label replay."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import sys

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import binomtest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import (
    fullpaper as fp,
    fullpaper_protocol as spec,
    fullpaper_stats as metrics,
)
from pipeline import fulltext, sentence_oof as oof, sources
from scripts import backtest_fullpaper as stage5
from scripts.backtest_factors import write_tables

REPORT = sources.DATA / "reports/stage5b_positive_audit.json"
OLD_SHA = "51fd3e453d548e4b1a4d0f2f2f235b678abc046513d894fd0170b3b7b12aeca7"
SEALED_NOTES_SHA = "7ee7f784177aa5ca7f5cfba5aa6d6bf92caa90d1673d26cbb90bfdde6e25929a"
RAW = sources.LOCAL / "stage5-llm-cache.jsonl"
VERIFIED = sources.LOCAL / "stage5-verified.jsonl"
RAW_SHA = "956b9eae7cc2f68c74531a1f93df1ad61085e6e911ba14c8363dc4b461a01234"
VERIFIED_SHA = "f3e4d01550949e23995c8975ea2009de3b0bf1fc94adc4ff3db48a20f87f2908"
BLIND = sources.LOCAL / "stage5b-blind.jsonl"
FORENSICS = sources.LOCAL / "stage5b-forensics.json"
ERROR_WORK = sources.LOCAL / "stage5b-error-worklist.json"
SEED = 20261207
C, LOGIT, IR, RANK, VERIFY = (
    "C_rank",
    "Hybrid_clean_logit",
    "IR_clean",
    "Hybrid_clean_rank",
    "LLM_fullpaper_verify",
)
POSITIVE = (IR, RANK, VERIFY)
FIELDS = {
    "blind_id",
    "doc_id",
    "sid",
    "text",
    "pdf",
    "pdf_sha256",
    "block_id",
    "char_span",
    "source_pages",
}
ERROR_TYPES = {
    "retrieval_or_table_gap",
    "wording_overread",
    "background_or_goal",
    "citation_misread",
    "nearby_context",
    "other_or_uncertain",
}


def old_report():
    sources.check_source(stage5.REPORT, OLD_SHA)
    return sources.read(stage5.REPORT)


def cached_inputs():
    """Cross-check both saved artifacts; no collector, client, key or network fallback."""
    old = old_report()
    sources.check_source(RAW, RAW_SHA)
    sources.check_source(VERIFIED, VERIFIED_SHA)
    hist = fp.ir_rows("historical400")
    scopes, _, labels = stage5.design(hist)
    dev = fp.ir_rows("dev")
    draw = spec.draw_dev(dev)
    if draw != old["corpus"]["dev_draw"] or set(hist) & set(draw):
        raise ValueError("registered sample changed")
    rows = {**hist, **{k: dev[k] for k in draw}}
    raw = {(r["cohort"], r["doc_id"], r["arm"]): r for r in sources.rows(RAW)}
    pred = {r["doc_id"]: r for r in sources.rows(VERIFIED)}
    if pred.keys() != rows.keys() or len(raw) != 2 * len(rows):
        raise ValueError("incomplete offline predictions")
    for k, cached in pred.items():
        group = "dev" if k in draw else "historical400"
        if cached["cohort"] != group:
            raise ValueError("mismatched cached cohort")
        unique = {}
        for item in sorted(
            raw[group, k, "intro"]["result"]["ranking"], key=lambda v: -v["risk_score"]
        ):
            unique.setdefault(item["sid"], item)
        decoded = fp.verdicts(raw[group, k, "verify"]["result"])
        localized = {
            sid: {
                **v,
                "body_evidence_ref": v["body_evidence_ref"]["chunk_id"]
                if v["body_evidence_ref"]
                else spec.NO_EVIDENCE,
            }
            for sid, v in cached["verified"].items()
        }
        if list(unique.values()) != cached["ranking"] or decoded != localized:
            raise ValueError("raw and located scores differ")
    columns, _, _ = stage5.inputs(rows, labels, pred)
    return old, rows, pred, columns, scopes["content39"], draw


def fit_logit(train, nonnegative=False):
    x, y, weights = oof.train_arrays(train, [0, 1, 2])
    mean, scale = x.mean(0), x.std(0)
    scale[scale < 1e-12] = 1
    z = (x - mean) / scale

    def objective(params):
        beta, intercept = params[:-1], params[-1]
        logits = z @ beta + intercept
        residual = weights * (expit(logits) - y)
        return (
            weights @ (np.logaddexp(0, logits) - y * logits) + beta @ beta / 2,
            np.r_[z.T @ residual + beta, residual.sum()],
        )

    fit = minimize(
        objective,
        np.zeros(4),
        method="L-BFGS-B",
        jac=True,
        bounds=[(0, None)] * 3 + [(None, None)] if nonnegative else None,
        options={"maxiter": 200, "ftol": 1e-11, "gtol": 1e-7},
    )
    if not fit.success:
        raise ValueError("LOPO optimization failed")
    beta, intercept = fit.x[:-1], fit.x[-1]
    raw = beta / scale
    return dict(
        beta=beta.tolist(),
        intercept=intercept,
        raw_beta=raw.tolist(),
        raw_intercept=intercept - mean @ raw,
        mean=mean.tolist(),
        scale=scale.tolist(),
    )


def forensics(inputs):
    old, rows, pred, cols, main, _ = inputs
    categories = sources.read(sources.DATA / "reports/stage2_summary.json")["readings"][
        "reviews"
    ]
    names = [IR, LOGIT, RANK, "Hybrid_nonnegative_logit"]
    observed, within, cross, folds = {n: [] for n in names}, [], {}, {}
    for k in main:
        train = [cols[j] for j in main if j != k]
        x, y = cols[k]["x"], cols[k]["y"]
        fitted = oof.predict(train, [cols[k]], [0, 1, 2])
        free, bounded = fit_logit(train), fit_logit(train, True)
        folds[k] = dict(unconstrained=free, nonnegative=bounded)
        probability = expit(x @ free["raw_beta"] + free["raw_intercept"])
        np.testing.assert_allclose(
            probability, fitted["logit"][0], atol=1e-12, rtol=1e-12
        )
        bounded_score = expit(x @ bounded["raw_beta"] + bounded["raw_intercept"])
        for name, scores in zip(
            names,
            (x[:, 0], fitted["logit"][0], fitted["rank"][0], bounded_score),
            strict=True,
        ):
            observed[name].append(metrics.paper_metrics(scores, y))
        category = cross.setdefault(
            categories[k],
            dict(
                papers=0,
                all_anchor_sentences=0,
                verdict=Counter(),
                pool_verdict_all=Counter(),
            ),
        )
        category["papers"] += 1
        pool = pred[k]["verified"]
        sids = [s["sid"] for s in rows[k]["sentences"]]
        mask = np.array([s in pool for s in sids])
        category["pool_verdict_all"].update(v["verdict"] for v in pool.values())
        for sid, positive in zip(sids, y, strict=True):
            if positive:
                category["all_anchor_sentences"] += 1
                category["verdict"][
                    pool[sid]["verdict"] if sid in pool else "outside_pool"
                ] += 1
        if y[mask].any():
            within.append(
                dict(
                    doc_id=k,
                    n=int(mask.sum()),
                    anchors=int(y[mask].sum()),
                    **{
                        arm: dict(
                            zip(
                                ("auc", "hit1"),
                                oof.measurements(x[mask, i], y[mask])[:2],
                                strict=True,
                            )
                        )
                        for i, arm in enumerate((IR, "LLM_intro_rank", VERIFY))
                    },
                )
            )
    table = {
        name: metrics.summarize(values, [cols[k]["y"] for k in main])
        for name, values in observed.items()
    }
    for name in (IR, LOGIT, RANK):
        for m in ("auc", "hit1", "hit3", "hit5"):
            if abs(table[name][m] - old["content39"][name][m]) > 1e-6:
                raise ValueError("published LOPO endpoint did not reproduce")
    beta = np.array([v["unconstrained"]["beta"] for v in folds.values()])
    all_train = [cols[k] for k in main]
    return dict(
        columns=[IR, "LLM_intro_rank", VERIFY],
        folds=folds,
        n_folds=len(folds),
        negative_per_column=(beta < 0).sum(0).tolist(),
        both_llm_negative=int(((beta[:, 1:] < 0).all(1)).sum()),
        all39=dict(
            unconstrained=fit_logit(all_train), nonnegative=fit_logit(all_train, True)
        ),
        lopo=table,
        pool_by_paper=within,
        categories=cross,
        pool_macro={
            arm: {m: np.mean([p[arm][m] for p in within]) for m in ("auc", "hit1")}
            for arm in (IR, "LLM_intro_rank", VERIFY)
        },
    )


def choices(inputs):
    old, rows, pred, cols, main, draw = inputs
    train = [cols[k] for k in main]
    fits = oof.predict(train, [cols[k] for k in draw], [0, 1, 2])
    prior = {p["doc_id"]: p for p in old["dev_audit"]["pairs"]}
    selections = {}
    for j, k in enumerate(draw):
        sids = [s["sid"] for s in rows[k]["sentences"]]
        ir = dict(zip(sids, cols[k]["x"][:, 0], strict=True))
        ir3 = fp.top_ids(k, sids, ir, 3)
        pool = pred[k]["verified"]
        # Stable severity sort preserves IR order and the frozen hash tie-break.
        body = sorted(
            fp.top_ids(k, pool, ir, len(pool)), key=lambda s: -pool[s]["severity"]
        )
        arms = {C: prior[k]["stage4"], IR: ir3[0], VERIFY: body[0]}
        for name, method in ((LOGIT, "logit"), (RANK, "rank")):
            arms[name] = fp.top_ids(
                k, sids, dict(zip(sids, fits[method][j], strict=True)), 1
            )[0]
        if arms[LOGIT] != prior[k]["stage5"]:
            raise ValueError("frozen dev Top-1 changed")
        selections[k] = dict(arms=arms, ir3=ir3, pool=pool)
    return selections


def triggers(choice):
    arms, pool = choice["arms"], choice["pool"]
    adverse = {s for s, v in pool.items() if v["verdict"] in spec.ADVERSE}
    high = {s for s in adverse if pool[s]["severity"] >= 60}
    higher = {s for s in high if pool[s]["severity"] >= 75}
    body = {arms[VERIFY]}
    return dict(
        verify_top1_adverse=body & adverse,
        verify_top1_60=body & high,
        verify_top1_75=body & higher,
        all60=high,
        all75=higher,
        ir3_adverse60=set(choice["ir3"]) & high,
        ir1_adverse={arms[IR]} & adverse,
        ir1_adverse60={arms[IR]} & high,
        c1_adverse={arms[C]} & adverse,
        c1_adverse60={arms[C]} & high,
    )


def frozen_labels(old):
    notes = old["dev_audit"]["judgments"]
    keyed = {(p["doc_id"], p["sid"]): p for p in notes}
    if len(keyed) != len(notes) or len(notes) != 45:
        raise ValueError("expected 45 unique frozen judgments")
    return keyed


def masked_packets(inputs, selected):
    old, rows, _, _, _, draw = inputs
    frozen = frozen_labels(old)
    papers, packets = fulltext.roster("dev"), []
    for k in draw:
        pick = selected[k]
        sids = {pick["arms"][arm] for arm in POSITIVE} | triggers(pick)["all60"]
        need = {s for s in sids if (k, s) not in frozen}
        ir = sources.read(sources.ROOT / rows[k]["bundle"] / "ir.json")
        found = set()
        for s in ir["layer1_structure"]["sentences"]:
            if s["sid"] in need:
                found.add(s["sid"])
                packets.append(
                    dict(
                        doc_id=k,
                        sid=s["sid"],
                        text=s["text"],
                        pdf=str(papers[k].path.relative_to(sources.ROOT)),
                        pdf_sha256=papers[k].sha,
                        block_id=s["block_id"],
                        char_span=s["char_span"],
                        source_pages=sorted(
                            {v["page"] for v in s["source_spans"] if v.get("page")}
                        ),
                    )
                )
        if found != need:
            raise ValueError("missing blind candidate")
    packets.sort(key=lambda p: (p["doc_id"], p["sid"]))
    random.Random(SEED).shuffle(packets)
    return [dict(blind_id=i, **p) for i, p in enumerate(packets, 1)]


def write_blind(packets, path):
    text = "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in packets)
    if path.exists():
        if path.read_text() != text:
            raise ValueError("existing blind packet differs")
        return
    path.write_text(text, encoding="utf-8")


def validate_notes(packets, notes):
    import pymupdf

    if any(set(p) != FIELDS for p in packets):
        raise ValueError("unexpected blind packet fields")

    if len(notes) != len(packets) or len({n["blind_id"] for n in notes}) != len(
        packets
    ):
        raise ValueError("incomplete or duplicate blind judgments")
    by_id = {p["blind_id"]: p for p in packets}
    registered = fulltext.roster("dev")
    pages = {}
    validated = []
    for n in sorted(notes, key=lambda r: r["blind_id"]):
        p = by_id[n["blind_id"]]
        k = p["doc_id"]
        if (
            (k, p["sid"]) != (n["doc_id"], n["sid"])
            or type(n["useful"]) is not bool
            or not n["reason"].strip()
        ):
            raise ValueError("judgment does not match blind packet")
        if k not in pages:
            src = registered[k]
            if sources.ROOT / p["pdf"] != src.path or p["pdf_sha256"] != src.sha:
                raise ValueError("original PDF mismatch")
            sources.check_source(src.path, src.sha)
            with pymupdf.open(src.path) as pdf:
                pages[k] = len(pdf)
        if (
            not isinstance(n["body_pages"], list)
            or not n["body_pages"]
            or not all(
                type(i) is int and 1 <= i <= pages[k]
                for i in [n["page"], *n["body_pages"]]
            )
        ):
            raise ValueError("invalid original-PDF evidence page")
        validated.append(
            {
                **n,
                **{
                    f: p[f]
                    for f in ("block_id", "char_span", "pdf_sha256", "source_pages")
                },
            }
        )
    return validated


def pair_stats(a, b):
    d = np.asarray(a, dtype=int) - np.asarray(b, dtype=int)
    wins, losses = int((d > 0).sum()), int((d < 0).sum())
    draws = (
        np.random.default_rng(spec.BLIND_SEED)
        .choice(d, (oof.PAIRED_DRAWS, len(d)))
        .mean(axis=1)
    )
    return dict(
        difference=d.mean(),
        bootstrap95=np.quantile(draws, [0.025, 0.975]).tolist(),
        only_arm=wins,
        only_reference=losses,
        exact_mcnemar_p=binomtest(wins, wins + losses).pvalue if wins + losses else 1.0,
    )


def summarize(keys, selected, judged):
    hits = {
        arm: [judged[k, selected[k]["arms"][arm]]["useful"] for k in keys]
        for arm in (C, LOGIT, *POSITIVE)
    }
    rules = {name: [] for name in triggers(selected[keys[0]])}
    for k in keys:
        for name, sids in triggers(selected[k]).items():
            if sids:
                rules[name].append([judged[k, s]["useful"] for s in sorted(sids)])
    alerts = {}
    for name, groups in rules.items():
        sentences = [v for group in groups for v in group]
        alerts[name] = {
            **metrics.proportion(sum(sentences), len(sentences)),
            "papers": len(groups),
            "covered_papers_with_hit": metrics.proportion(
                sum(map(any, groups)), len(groups)
            ),
            "coverage": len(groups) / len(keys),
            "abstained": len(keys) - len(groups),
            "abstention": 1 - len(groups) / len(keys),
        }
    return dict(
        n_papers=len(keys),
        top1={arm: metrics.proportion(sum(v), len(v)) for arm, v in hits.items()},
        pairs={
            arm: {ref: pair_stats(hits[arm], hits[ref]) for ref in (C, IR)}
            for arm in (*POSITIVE, LOGIT)
        },
        alerts=alerts,
    )


def record(inputs, path, errors_path=None):
    old, rows, pred, cols, _, draw = inputs
    supplied = sources.read(path)
    notes = supplied["new_judgments"] if isinstance(supplied, dict) else supplied
    fields = ("blind_id", "doc_id", "sid", "page", "body_pages", "useful", "reason")
    notes = [{k: n[k] for k in fields} for n in notes]
    sealed = json.dumps(notes, ensure_ascii=False, indent=2).encode()
    if hashlib.sha256(sealed).hexdigest() != SEALED_NOTES_SHA:
        raise ValueError("published audit requires the sealed new judgments")
    packets = sources.rows(BLIND)
    # Authenticate the physical source and the sealed notes before joining to arm labels.
    notes = validate_notes(packets, notes)
    selected = choices(inputs)
    if packets != masked_packets(inputs, selected):
        raise ValueError("blind file differs from frozen selection")
    locked = frozen_labels(old)
    new = {(n["doc_id"], n["sid"]): n for n in notes}
    if new.keys() & locked.keys():
        raise ValueError("new judgment overwrites a frozen judgment")
    judged = {**locked, **new}
    overlap = set(old["corpus"]["stage4_overlap"])
    contaminated = set(old["protocol"]["archived_metadata_inputs"]["dev"])
    subsets = dict(
        all30=draw,
        clean22=[k for k in draw if k not in contaminated],
        new22=[k for k in draw if k not in overlap],
        old8=[k for k in draw if k in overlap],
    )
    if list(map(len, subsets.values())) != [30, 22, 22, 8]:
        raise ValueError("published subset membership changed")
    errors = [
        (k, s)
        for k in draw
        for s in sorted(triggers(selected[k])["all60"])
        if not judged[k, s]["useful"]
    ]
    detail = (
        sources.read(errors_path)
        if errors_path
        else (supplied.get("false_positives", []) if isinstance(supplied, dict) else [])
    )
    reviewed = {(v["doc_id"], v["sid"]): v for v in detail}
    if set(errors) != reviewed.keys():
        if detail:
            raise ValueError("false-positive review keys differ")
        stage5.write_json(
            ERROR_WORK,
            [
                dict(
                    doc_id=k, sid=s, judgment=judged[k, s], model=pred[k]["verified"][s]
                )
                for k, s in errors
            ],
        )
        print(
            f"{len(errors)} alert errors ready for attribution in {ERROR_WORK.name}; supply --errors to finish."
        )
        return
    if len(reviewed) != len(detail) or any(
        v["category"] not in ERROR_TYPES or not v["explanation"].strip() for v in detail
    ):
        raise ValueError("invalid error attribution")
    previously = {name: [] for name in ("pool", "adverse", "severity60", "intro_top5")}
    for (k, s), n in locked.items():
        v = selected[k]["pool"].get(s)
        if v is None:
            continue
        sids = [t["sid"] for t in rows[k]["sentences"]]
        top5 = fp.top_ids(k, sids, dict(zip(sids, cols[k]["x"][:, 1], strict=True)), 5)
        for name, test in (
            ("pool", True),
            ("adverse", v["verdict"] in spec.ADVERSE),
            ("severity60", v["severity"] >= 60),
            ("intro_top5", s in top5),
        ):
            if test:
                previously[name].append((k, n["useful"]))
    papers = {}
    for k in draw:
        papers[k] = dict(
            arms=selected[k]["arms"],
            ir_top3=selected[k]["ir3"],
            triggers={
                name: sorted(sids) for name, sids in triggers(selected[k]).items()
            },
        )
    history = forensics(inputs)
    raw_beta = history["all39"]["unconstrained"]["raw_beta"]
    examples = []
    # These three previously adjudicated sentences were named in the follow-up question.
    for k, sid in (("C01-2024", "s013"), ("A02-2025", "s016"), ("B07-2025", "s017")):
        sids = [s["sid"] for s in rows[k]["sentences"]]
        x = cols[k]["x"]
        index = sids.index(sid)
        scores = {"ir_only_rank": x[:, 0], "unconstrained_rank": x @ raw_beta}
        examples.append(
            dict(
                doc_id=k,
                sid=sid,
                useful=locked[k, sid]["useful"],
                intro_score=x[index, 1],
                severity=x[index, 2],
                **{
                    label: fp.top_ids(
                        k, sids, dict(zip(sids, score, strict=True)), len(sids)
                    ).index(sid)
                    + 1
                    for label, score in scores.items()
                },
            )
        )
    report = dict(
        status="complete",
        protocol=dict(
            stage5_sha256=OLD_SHA,
            cache_sha256=RAW_SHA,
            verified_sha256=VERIFIED_SHA,
            model_calls=0,
            draw_seed=spec.DRAW_SEED,
            blind_seed=SEED,
            bootstrap_seed=spec.BLIND_SEED,
            bootstrap_draws=oof.PAIRED_DRAWS,
            old_judgments=45,
            new_judgments=len(notes),
            positive_targets=sum(
                len({p["arms"][a] for a in POSITIVE} | triggers(p)["all60"])
                for p in selected.values()
            ),
            blind_sha256=sources.digest(BLIND),
            sealed_judgments_sha256=SEALED_NOTES_SHA,
        ),
        historical=history,
        previously_named_examples=examples,
        subsets=subsets,
        dev={n: summarize(keys, selected, judged) for n, keys in subsets.items()},
        previously_judged_pool={
            subset: {
                name: metrics.proportion(
                    sum(hit for k, hit in v if k in ids), sum(k in ids for k, _ in v)
                )
                for name, v in previously.items()
            }
            for subset, ids in subsets.items()
        },
        papers=papers,
        frozen_judgments=list(locked.values()),
        new_judgments=notes,
        false_positives=[reviewed[key] for key in errors],
    )
    tmp = REPORT.with_suffix(".partial")
    write_tables(tmp, report)
    tmp.replace(REPORT)
    print(f"Recorded {len(notes)} new judgments and {len(errors)} false positives.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="phase", required=True)
    sub.add_parser("forensics")
    sub.add_parser("blind")
    rec = sub.add_parser("record")
    rec.add_argument("judgments", type=Path)
    rec.add_argument("--errors", type=Path)
    args = parser.parse_args()
    inputs = cached_inputs()
    if args.phase == "forensics":
        stage5.write_json(FORENSICS, forensics(inputs))
        print("Recorded 39 historical folds and the full fit.")
    elif args.phase == "blind":
        packets = masked_packets(inputs, choices(inputs))
        write_blind(packets, BLIND)
        print(
            f"{len(packets)} new masked sentences. All 45 published judgments are frozen."
        )
    else:
        record(inputs, args.judgments, args.errors)


if __name__ == "__main__":
    main()
