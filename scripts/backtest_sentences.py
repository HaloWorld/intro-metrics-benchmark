"""Run the frozen Stage 4 historical backtest, then draw or record the separate dev audit."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import (
    backtest_stats as stats,
    sentence_alpha as alpha,
    sentence_oof as oof,
    sentence_semantics as sem,
    sources,
)
from scripts import backtest_factors as stage3, stage4_features as features
from scripts.analyze_stage2 import SEEN

REPORT = sources.DATA / "reports/stage4_backtest.json"
BLIND = sources.LOCAL / "stage4-blind.jsonl"


def historical(llm):
    inventory, targets, scopes, anchors, _, _ = stage3.load_history()
    rows = stage3.keyed(sources.rows(features.matrix_path("historical400", llm=llm)), "doc_id")
    if rows.keys() != inventory.keys():
        raise ValueError("incomplete historical matrix")
    labels = {k: oof.labels_for(rows[k], anchor) for k, anchor in anchors.items()}
    return (
        rows,
        labels,
        sorted(scopes["content39"]),
        sorted(scopes["criticism43"]),
        sorted(k for k, t in targets.items() if t["content39"] == 0),
    )


def model_inputs(scored, labels, layers):
    order = list(dict.fromkeys(k for names in layers.values() for k in names))
    columns = {tier: [order.index(k) for k in names] for tier, names in layers.items()}
    papers = {
        k: {"x": np.column_stack([v[name] for name in order]), "y": labels.get(k)}
        for k, v in scored.items()
    }
    return papers, columns


def backtest(llm=False):
    rows, labels, main, sensitivity, controls = historical(llm)
    if (len(main), len(sensitivity), len(controls)) != (39, 43, 87):
        raise ValueError("historical cohorts changed")
    scored = {key: oof.single_scores(row) for key, row in rows.items()}
    family = [*alpha.OLD, *alpha.IR, *sem.SEM, *(sem.LLM if llm else ())]
    names = ["random", "char_len", oof.PAIR, *family]
    singles = oof.single_table(main, rows, scored, labels, names, family)
    extra = oof.single_table(sensitivity, rows, scored, labels, names, family)
    # A constant random reference has no correlation coefficient.
    corr_names = [k for k in names if k != "random"]
    joined = np.vstack([np.concatenate([scored[k][name] for k in main]) for name in corr_names])
    with np.errstate(divide="ignore", invalid="ignore"):
        corr = np.corrcoef(joined)
    alert_labels = [1] * len(main) + [0] * len(controls)
    for name in names:
        agg = np.array([oof.alarm(scored[k][name]) for k in main + controls])
        singles[name]["alarm_auc"] = dict(
            max=stats.auc(agg[:, 0], alert_labels), top3_mean=stats.auc(agg[:, 1], alert_labels)
        )
        singles[name]["corr"] = {
            ref: (corr[corr_names.index(name), corr_names.index(ref)] if name != "random" else None)
            for ref in ("char_len", alpha.USC, alpha.LONG)
        }
    layers = oof.feature_sets(llm)
    papers, columns = model_inputs(scored, labels, layers)
    obs, predictions, alarms, choices, winner = oof.lopo(
        {k: papers[k] for k in main}, [papers[k] for k in controls], columns
    )
    chance = np.mean([oof.chance(labels[k]) for k in main], axis=0)
    nonlong = oof.nonlong_table(main, rows, labels, predictions)
    combos = {}
    for name, values in obs.items():
        alert = np.mean(alarms[name], axis=0)
        combos[name] = dict(
            n=len(main),
            **oof.summary(values, chance),
            alarm_auc=dict(max=alert[0], top3_mean=alert[1]),
            nonlong=nonlong[name],
        )
    base = {
        name: [oof.measurements(scored[k][name], labels[k]) for k in main]
        for name in (alpha.USC, oof.PAIR)
    }
    paired = oof.paired({k: v for k, v in obs.items() if not k.startswith("A_")}, base)
    # Fold predictions with individual labels are intentionally excluded from the Git report.
    path = sources.LOCAL / "stage4-oof.jsonl"
    with path.open("w") as out:
        for i, key in enumerate(main):
            row = dict(
                doc_id=key,
                sids=[s["sid"] for s in rows[key]["sentences"]],
                nested=choices[key],
                scores={k: [float(s) for s in v[i]] for k, v in predictions.items()},
            )
            out.write(json.dumps(row, separators=(",", ":")) + "\n")
    table = dict(
        protocol=dict(
            seed=stats.SEED,
            historical_matrix_sha256=hashlib.sha256(
                features.matrix_path("historical400", llm=llm).read_bytes()
            ).hexdigest(),
            within_paper_permutations=stats.DRAWS,
            paired_draws=oof.PAIRED_DRAWS,
            factors_bh=len(family),
            paired_holm=len(paired),
            nonmodal_min=5,
            nonlong_max_ir_tokens=oof.NONLONG_MAX_TOKENS,
            embedding=sem.EMBED,
            nli=sem.NLI,
            llm_run=llm,
            llm_model=next(iter(sem.llm_cache().values()))["model"] if llm else None,
        ),
        corpus=dict(
            historical=len(rows),
            content39=len(main),
            criticism43=len(sensitivity),
            controls87=len(controls),
            sentences=sum(len(row["tokens"]) for row in rows.values()),
            main_sentences=sum(len(labels[k]) for k in main),
            main_positive_sentences=int(sum(labels[k].sum() for k in main)),
            dev_unseen=112,
            dev_excluded=sorted(SEEN),
        ),
        hard_references=["random", "char_len", alpha.USC, oof.PAIR],
        single_ranking=sorted(family, key=lambda k: (-singles[k]["hit3"], -singles[k]["auc"], k)),
        content39=singles,
        criticism43=extra,
        correlation_order=corr_names,
        sentence_pearson=dict(zip(corr_names, corr, strict=True)),
        tiers=layers,
        oof=combos,
        paired_tests=paired,
        selected_for_dev=winner,
        inner_selections=dict(Counter(choices.values())),
    )
    table["sentence_pearson"] = {
        name: list(line) for name, line in table["sentence_pearson"].items()
    }
    stage3.write_tables(REPORT, table)
    print(f"Historical results written for {len(family)} factors and {len(main)} outer folds.")


def blind_draw():
    table = sources.read(REPORT)
    tier, mode = table["selected_for_dev"].split("_")
    llm = table["protocol"]["llm_run"]
    if (
        hashlib.sha256(features.matrix_path("historical400", llm=llm).read_bytes()).hexdigest()
        != table["protocol"]["historical_matrix_sha256"]
    ):
        raise ValueError("historical feature matrix changed since OOF selection")
    rows, labels, main, _, _ = historical(llm)
    dev = stage3.keyed(
        sources.rows(features.build("dev", tier in ("D", "E"), tier == "E")), "doc_id"
    )
    roster = stage3.keyed(sources.rows(sources.DATA / "benchmark/dev.jsonl"), "id")
    keys = sorted(dev)
    if set(keys) != roster.keys() - SEEN or len(keys) != 112 or set(keys) & set(rows):
        raise ValueError("dev audit roster mismatch")
    names = oof.feature_sets(llm)[tier]

    def inputs(row):
        return {
            "x": np.column_stack([row["scores"][v] for v in names]),
            "y": labels.get(row["doc_id"]),
        }

    scores = oof.predict(
        [inputs(rows[k]) for k in main], [inputs(dev[k]) for k in keys], list(range(len(names)))
    )[mode]
    all_picks = {}
    for key, score in zip(keys, scores, strict=True):
        best = score.max()
        tied = [s for s, v in zip(dev[key]["sentences"], score, strict=True) if v == best]
        pick = min(tied, key=lambda s: sem.digest([stats.SEED, key, s["sid"]]))
        all_picks[key] = pick
    (sources.LOCAL / "stage4-dev-top1.json").write_text(json.dumps(all_picks, sort_keys=True))
    packets = []
    for i, key in enumerate(random.Random(stats.SEED).sample(keys, 20), 1):
        s = all_picks[key]
        ir = sources.read(sources.ROOT / dev[key]["bundle"] / "ir.json")
        original = next(
            sent for sent in ir["layer1_structure"]["sentences"] if sent["sid"] == s["sid"]
        )
        pdf = sources.LOCAL / "seed120/pdfs" / f"{key}.pdf"
        checksum = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if checksum != roster[key]["source"]["sha256"]:
            raise ValueError(f"{key}: audit PDF differs from registered original")
        packets.append(
            dict(
                blind_id=i,
                doc_id=key,
                sid=s["sid"],
                block_id=s["block_id"],
                char_span=s["char_span"],
                text=original["text"],
                pdf=str(pdf.relative_to(sources.ROOT)),
                sha256=checksum,
                intro_pages=roster[key]["intro_pages"],
                source_pages=sorted(
                    {sp["page"] for sp in original["source_spans"] if sp.get("page")}
                ),
            )
        )
    BLIND.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in packets))
    print(f"{len(keys)} top sentences selected; {len(packets)} masked packets at {BLIND}.")


def record_audit(judgments):
    from math import sqrt

    packets = sources.rows(BLIND)
    notes = sources.read(judgments)
    if len(notes) != 20 or len(packets) != 20:
        raise ValueError("all 20 sampled PDFs require a judgment")
    entries = []
    for packet, note in zip(packets, notes, strict=True):
        if (
            any(note[k] != packet[k] for k in ("blind_id", "doc_id", "sid"))
            or type(note["useful"]) is not bool
            or not note["reason"]
            or note["page"] not in packet["intro_pages"]
        ):
            raise ValueError(f"invalid masked judgment {packet['blind_id']}")
        entries.append(
            {
                **note,
                "block_id": packet["block_id"],
                "char_span": packet["char_span"],
                "pdf_sha256": packet["sha256"],
            }
        )
    n, hits = len(entries), sum(v["useful"] for v in entries)
    p, z = hits / n, 1.959963984540054
    c, radius = p + z * z / (2 * n), z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    d = 1 + z * z / n
    table = sources.read(REPORT)
    table["dev_audit"] = dict(
        n=n,
        useful=hits,
        precision=p,
        wilson95=[(c - radius) / d, (c + radius) / d],
        stage2=dict(useful=5, prompts=23, precision=5 / 23),
        diff_pp=100 * (p - 5 / 23),
        groups=dict(Counter(r["category"] for r in entries)),
        judgments=entries,
    )
    stage3.write_tables(REPORT, table)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="phase", required=True)
    sub.add_parser("historical").add_argument("--llm", action="store_true")
    sub.add_parser("blind")
    sub.add_parser("record").add_argument("judgments", type=Path)
    args = parser.parse_args()
    if args.phase == "historical":
        backtest(args.llm)
    elif args.phase == "blind":
        blind_draw()
    else:
        record_audit(args.judgments)
