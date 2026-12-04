"""Frozen paper-level endpoints, fitted transforms and selective alert denominators."""

from collections import Counter
import numpy as np
from scipy.stats import binomtest

from . import backtest_stats as stats, fullpaper_protocol as spec, sentence_oof as oof


def paper_metrics(scores, y):
    cutoff = np.sort(scores)[-min(8, len(scores))]
    above, tied = scores > cutoff, scores == cutoff
    slots = min(8, len(y)) - above.sum()
    recall = (y[above].sum() + slots * y[tied].mean()) / y.sum()
    return [*oof.measurements(scores, y), *(stats.top_hits(scores, y, k) for k in (8, 10)), recall]


def summarize(values, masks):
    if not values:
        return {"n": 0}
    names = ("auc", *(f"hit{k}" for k in spec.KS), "recall8")
    out = dict(n=len(values), **dict(zip(names, np.mean(values, axis=0), strict=True)))
    for k in spec.KS:
        chance = np.mean([1 - stats.miss_chance(len(y), y.sum(), min(k, len(y))) for y in masks])
        out[f"random{k}"] = chance
        out[f"lift{k}"] = out[f"hit{k}"] / chance
    return out


def evaluate(keys, controls, rows, columns, fixed, fitted, labels):
    """Targets share their held-case fit. No target labels reach either fitted transform."""
    names = [*fixed, *fitted]
    raw, short, alarms = ({name: [] for name in names} for _ in range(3))
    masks, short_masks = [], []
    order = list(range(len(next(iter(columns.values()))["x"][0])))
    for key in keys:
        train = [columns[k] for k in keys if k != key]
        target = [key, *controls]
        fit = oof.predict(train, [columns[k] for k in target], order)
        predictions = {name: fit[method] for name, method in fitted.items()}
        predictions.update({name: [values[k] for k in target] for name, values in fixed.items()})
        y = labels[key]
        masks.append(y)
        take = np.asarray(rows[key]["tokens"]) <= oof.NONLONG_MAX_TOKENS
        short_y = y[take]
        valid = short_y.any() and not short_y.all()
        if valid:
            short_masks.append(short_y)
        for name, (held, *outside) in predictions.items():
            raw[name].append(paper_metrics(held, y))
            if valid:
                short[name].append(paper_metrics(held[take], short_y))
            if controls:
                a = np.asarray(oof.alarm(held))
                b = np.asarray([oof.alarm(s) for s in outside])
                alarms[name].append(((a > b) + 0.5 * (a == b)).mean(axis=0))
    tables = {}
    for name in names:
        tables[name] = summarize(raw[name], masks)
        tables[name]["nonlong"] = summarize(short[name], short_masks)
        if controls:
            tables[name]["alarm_auc"] = dict(
                zip(("max", "top3_mean"), np.mean(alarms[name], axis=0), strict=True)
            )
    return tables, raw


def pool_summary(keys, predictions, rows, labels):
    hits, positives, recalls = [], [], []
    for k in keys:
        keep = [s["sid"] in predictions[k]["verified"] for s in rows[k]["sentences"]]
        hits.append(int(labels[k][keep].sum()))
        positives.append(int(labels[k].sum()))
        recalls.append(hits[-1] / positives[-1])
    return dict(
        n=len(keys),
        size_histogram=dict(Counter(len(predictions[k]["verified"]) for k in keys)),
        paper_hit=np.mean(np.asarray(hits) > 0),
        macro_recall=np.mean(recalls),
        anchored_sentences_recovered=sum(hits),
        anchored_sentences=sum(positives),
        micro_recall=sum(hits) / sum(positives),
    )


def selective(main, controls, rows, predictions, labels):
    result = {}
    for name in ("severity60", "severity75", "adverse_verdict"):
        triggered, hits1, hits3 = [], [], []
        for k in [*main, *controls]:
            verdicts = predictions[k]["verified"]
            allowed = {
                sid: v["severity"]
                for sid, v in verdicts.items()
                if (
                    v["verdict"] in spec.ADVERSE
                    if name == "adverse_verdict"
                    else v["severity"] >= int(name[-2:])
                )
            }
            if not allowed:
                continue
            triggered.append(k)
            if k in main:
                take = [i for i, s in enumerate(rows[k]["sentences"]) if s["sid"] in allowed]
                scores = np.array([allowed[rows[k]["sentences"][i]["sid"]] for i in take])
                y = labels[k][take]
                hits1.append(float(stats.top_hits(scores, y, 1)))
                hits3.append(float(stats.top_hits(scores, y, 3)))
        n, total = len(triggered), len(main) + len(controls)
        result[name] = dict(
            triggered=n,
            abstained=total - n,
            total=total,
            coverage=n / total,
            abstention=1 - n / total,
            cases_triggered=len(hits1),
            controls_triggered=n - len(hits1),
            control_trigger_rate=(n - len(hits1)) / len(controls),
            case_top1_given_alert=np.mean(hits1) if hits1 else None,
            case_top3_given_alert=np.mean(hits3) if hits3 else None,
            labeled_case_share=len(hits1) / n if n else None,
        )
    return result


def proportion(hits, total):
    if not total:
        return dict(hits=0, n=0, precision=None, wilson95=None)
    ci = binomtest(hits, total).proportion_ci(method="wilson")
    return dict(hits=hits, n=total, precision=hits / total, wilson95=[ci.low, ci.high])


def paired_audit(pairs):
    a = np.array([p["stage5_useful"] for p in pairs], dtype=int)
    b = np.array([p["stage4_useful"] for p in pairs], dtype=int)
    d = a - b
    wins, losses = int((d == 1).sum()), int((d == -1).sum())
    boot = np.random.default_rng(spec.BLIND_SEED).choice(d, (oof.PAIRED_DRAWS, len(d))).mean(axis=1)
    out = dict(
        stage5=proportion(int(a.sum()), len(a)),
        stage4=proportion(int(b.sum()), len(b)),
        paired_difference=d.mean(),
        paired_bootstrap95=np.quantile(boot, [0.025, 0.975]).tolist(),
        both_hit=int(((a == 1) & (b == 1)).sum()),
        neither=int(((a == 0) & (b == 0)).sum()),
        stage5_only=wins,
        stage4_only=losses,
        exact_mcnemar_p=binomtest(wins, wins + losses).pvalue if wins + losses else 1.0,
    )
    for t in spec.THRESHOLDS:
        alarms = [p for p in pairs if p["severity"] >= t and p["verdict"] in spec.ADVERSE]
        out[f"severity{t}"] = dict(
            **proportion(sum(p["stage5_useful"] for p in alarms), len(alarms)),
            coverage=len(alarms) / len(a),
            abstained=len(a) - len(alarms),
        )
    return out
