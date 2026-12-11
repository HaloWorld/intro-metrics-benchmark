from collections import Counter
from decimal import Decimal

import numpy as np

from evaluation.reliability_audit.cohorts import read
from evaluation.reliability_audit.statistics import divide, metric
from evaluation.rubric_v2_pilot.analysis import (
    Comparisons,
    Panel,
    bounded,
    difference,
    distribution,
    missingness,
    pool_arrays,
    stability,
)
from publication_review.model import canonical, sha
from publication_review.storage import digest, dump, write_bytes

from .models import conditional_signal, type_effects
from .protocol import DIMS, HERE, ROOT, WORK
from .runner import VERSIONS

HOT = (("advance", 1.5), ("advance", 2.0), ("support", 1.5), ("mechanism", 1.5))
SEED = 20261210


def paired(panel, values, lo, hi):
    a, b = values
    aa, bb = [bounded(panel, v, lo, hi) for v in values]
    return {"V1": aa, "V1.5": bb, "delta": bounded(panel, b - a, lo - hi, hi - lo)}


def cross_counts(panel, values, limit=1):
    """Counts on the common papers; missing bounds allow every missing paper 0..limit."""
    arrays = []
    metrics = []
    for v in values:
        mask = np.isfinite(v)
        counts = panel.w @ np.nan_to_num(v)
        bounds = (counts[0], counts[0] + limit * (~mask).sum())
        arrays.append(counts)
        metrics.append(metric(counts, bounds))
    return {
        "V1": metrics[0],
        "V1.5": metrics[1],
        "delta": difference(arrays[1], arrays[0], metrics[1], metrics[0]),
    }


def boundaries(panel, scores, common):
    table, events = {}, {}
    for j, dim in enumerate(DIMS, 1):
        rr = {}
        for low in np.arange(0, 4, 0.5):
            crossed = []
            for s in scores:
                pair = s[:, :, j]
                crossed.append(
                    np.where(common, (pair.min(1) <= low) & (pair.max(1) > low), np.nan)
                )
            event = cross_counts(panel, crossed)
            rr[f"{low:g}↔{low + 0.5:g}"] = event
            if (dim, low) in HOT:
                events[dim, low] = crossed
        table[dim] = rr
    agg = [np.sum([events[h][k] for h in HOT], axis=0) for k in range(2)]
    return {
        "by_dimension": table,
        "hotspot_combined": cross_counts(panel, agg, len(HOT)),
        "hotspot_deltas": [int(np.nansum(events[h][1] - events[h][0])) for h in HOT],
        "paired_papers": int(common.sum()),
        "registered": len(common),
    }


def advice_band(scores):
    return np.where(
        np.isfinite(scores[:, :, 0]),
        np.minimum(2, (scores[:, :, 1:] < 2).sum(2)),
        np.nan,
    )


def compare_stability(panel, scores, common, bands):
    output, raws = {}, []
    for name, s, grades in zip(VERSIONS, scores, bands):
        stats, raw = stability(panel, s, {})
        delta = s[:, 1] - s[:, 0]
        l1 = abs(delta[:, 1:]).sum(1)
        equal = np.where(common, delta[:, 0] == 0, np.nan)
        cancelled = np.where(common, (delta[:, 0] == 0) & (l1 > 0), np.nan)
        flip = np.where(common, grades[:, 0] != grades[:, 1], np.nan)
        stats["advice_flip"] = bounded(panel, flip, 0, 1)
        raw.update(
            {
                "total/SEM": np.sqrt(panel.mean(delta[:, 0] ** 2 / 2)),
                "total/MPAD": panel.mean(abs(delta[:, 0])),
                "L1_mean": panel.mean(l1),
                "cancellation": panel.mean(cancelled),
                "cancellation_given_total_equal": divide(
                    panel.mean(cancelled), panel.mean(equal)
                ),
                "advice_flip": panel.mean(flip),
            }
        )
        output[name] = stats
        raws.append(raw)
    output["delta"] = {
        k: difference(raws[1][k], raws[0][k], output["V1.5"][k], output["V1"][k])
        for k in raws[0]
    }
    return output


def median(panel, v):
    use = np.isfinite(v)
    if not use.any():
        return np.full(len(panel.w), np.nan)
    v, w = v[use], panel.w[:, use]
    ix = np.argsort(v)
    v = v[ix]
    cum = np.cumsum(w[:, ix], axis=1)
    n = cum[:, -1]
    left = np.argmax(cum >= ((n - 1) // 2 + 1)[:, None], axis=1)
    right = np.argmax(cum >= (n // 2 + 1)[:, None], axis=1)
    return np.where(n > 0, (v[left] + v[right]) / 2, np.nan)


def by_type(panel, scores, common):
    out = {}
    for typ in ("theory", "method", "empirical", "resource"):
        ix = np.array([p["type"] == typ for p in panel.papers])
        sub = panel.sub(ix)
        values = [z[ix, :, 0].mean(1) for z in scores]
        mech = [z[ix, :, 2].mean(1) for z in scores]
        med = [median(sub, v) for v in values]
        mets = [metric(m, (0, 16) if not common[ix].all() else None) for m in med]
        row = {
            "registered": int(ix.sum()),
            "paired": int(common[ix].sum()),
            "total_mean": paired(sub, values, 0, 16),
            "total_median": {
                "V1": mets[0],
                "V1.5": mets[1],
                "delta": difference(med[1], med[0], mets[1], mets[0]),
            },
            "mechanism_mean": paired(sub, mech, 0, 4),
            "mechanism_paper_below_2": paired(
                sub, [np.where(common[ix], v < 2, np.nan) for v in mech], 0, 1
            ),
            "mechanism_round_below_2": paired(
                sub,
                [
                    np.where(common[ix], (z[ix, :, 2] < 2).mean(1), np.nan)
                    for z in scores
                ],
                0,
                1,
            ),
        }
        out[typ] = row
    return out


def gradient(panel, grades, common):
    acc = np.array([p["tier"] != "Reject" for p in panel.papers])
    out = {}
    for tag in range(3):
        rows = []
        raw = []
        for g in grades:
            in_band = (g == tag).mean(1)
            yes = panel.w @ (in_band * acc)
            count = panel.w @ in_band
            rate = divide(yes, count)
            unknown_acc = int((~common & acc).sum())
            unknown_rej = int((~common & ~acc).sum())
            lower = (
                (yes[0] / (count[0] + unknown_rej))
                if count[0] + unknown_rej
                else (1.0 if unknown_acc else None)
            )
            upper = (
                ((yes[0] + unknown_acc) / (count[0] + unknown_acc))
                if count[0] + unknown_acc
                else (0.0 if unknown_rej else None)
            )
            rows.append(
                {
                    "accepted_rounds": int(2 * yes[0]),
                    "rounds": int(2 * count[0]),
                    "papers_in_band": int((in_band > 0).sum()),
                    "rate": metric(rate, (lower, upper)),
                }
            )
            raw.append(rate)
        out[str(tag)] = {
            "V1": rows[0],
            "V1.5": rows[1],
            "delta": difference(raw[1], raw[0], rows[1]["rate"], rows[0]["rate"]),
        }
    return out


def external(panel, scores, bands, common):
    out = {}
    for corpus in ("screen", "ccf_dev"):
        ix = np.array([p["corpus"] == corpus for p in panel.papers])
        sub = panel.sub(ix)
        pool = Comparisons(sub, corpus)
        (old, a), (new, b) = [pool.rounds(s[ix, :, 0]) for s in scores]
        out[corpus] = {
            "registered": int(ix.sum()),
            "paired_papers": int(common[ix].sum()),
            "pairs": pool.n,
            "V1": old,
            "V1.5": new,
            "auc_delta": {
                r: difference(b[r]["auc"], a[r]["auc"], new[r]["auc"], old[r]["auc"])
                for r in ("r1", "r2", "mean")
            },
        }
        if corpus == "screen":
            out[corpus]["advice_gradient"] = gradient(
                sub, [g[ix] for g in bands], common[ix]
            )
    return out


def decision(s, gates, choice=None):
    deltas = s["boundaries"]["hotspot_deltas"]
    stable = s["stability"]["delta"]
    sem, icc = stable["total/SEM"]["estimate"], stable["ICC"]["estimate"]
    auc = s["external"]["screen"]["auc_delta"]["mean"]["estimate"]
    miss = s["missing_and_cost"]["delta_missing"]["ci95"][0]
    hot = {
        "sum_decreases": sum(deltas) < 0,
        "none_increases": max(deltas) <= 0 and min(deltas) < 0,
        "each_decreases": max(deltas) < 0,
    }
    gate2 = auc is not None and auc >= gates["auc_minimum_delta"]
    gate3 = miss is not None and miss <= gates["missing_delta_lower95_maximum"]
    ok = (
        sem is not None
        and icc is not None
        and sem <= gates["sem_maximum_delta"]
        and icc >= gates["icc_minimum_delta"]
    )
    outcomes = {}
    for rule, condition in hot.items():
        checks = {
            "hotspots": bool(condition),
            "sem_and_icc": bool(ok),
            "stability": bool(condition and ok),
            "auc": bool(gate2),
            "missing": bool(gate3),
        }
        outcomes[rule] = {
            "conditions": checks,
            "recommendation": "Go to Held-out confirmation"
            if checks["stability"] and gate2 and gate3
            else "Keep Frozen V1",
        }
    options = {v["recommendation"] for v in outcomes.values()}
    return {
        "primary_hotspot_rule": choice,
        "sensitivity": outcomes,
        "recommendation": outcomes[choice]["recommendation"]
        if choice
        else (options.pop() if len(options) == 1 else "Pending hotspot definition"),
    }


def compute(papers, v1, v15, human, gates, draws=10_000, choice=None):
    panel = Panel(papers, draws)
    cells = [
        [[v[p["corpus"], p["id"], r] for r in ("r1", "r2")] for p in papers]
        for v in (v1, v15)
    ]
    common = np.array(
        [all(r["status"] == "valid" for r in (*a, *b)) for a, b in zip(*cells)]
    )
    scores = [pool_arrays(c, common, "V1")[0] for c in cells]
    bands = [advice_band(s) for s in scores]
    costs = {}
    rates = []
    for name, c in zip(VERSIONS, cells):
        costs[name], m = missingness(panel, c)
        rates.append(m)
    costs["delta_missing"] = difference(
        rates[1], rates[0], costs["V1.5"]["missing_rate"], costs["V1"]["missing_rate"]
    )
    dist = {}
    for j, dim in enumerate(DIMS, 1):
        dis = [distribution(panel, s[:, :, j], 4, 0.5) for s in scores]
        d = dict(zip(VERSIONS, dis))
        a, b = [m["largest_bin_share"]["estimate"] for m in dis]
        d["new_near_constant"] = None if None in (a, b) else a < 0.8 <= b
        dist[dim] = d
    s = {
        "registered": len(papers),
        "paired": int(common.sum()),
        "bootstrap_replicates": draws,
        "stability": compare_stability(panel, scores, common, bands),
        "boundaries": boundaries(panel, scores, common),
        "by_type": by_type(panel, scores, common),
        "type_effects": type_effects(panel, [v[:, :, 0] for v in scores], common),
        "external": external(panel, scores, bands, common),
        "distribution": dist,
        "conditional_signal": conditional_signal(panel, scores, human, common),
        "missing_and_cost": costs,
    }
    s["decision"] = decision(s, gates, choice)
    return s


def analyze(work=WORK):
    locks = read(work / "results.lock.json")
    if any(digest((work / n).read_bytes()) != h for n, h in locks.items()):
        raise ValueError("本批回执或材料校验失败")
    plan, base, results, ledger = [
        read(work / (name + ".json"))
        for name in ("request_plan", "v1", "results", "budget")
    ]
    if any(
        digest((HERE / n).read_bytes()) != h for n, h in plan["protocol_sha256"].items()
    ):
        raise ValueError("分析或量表与预登记不同")
    if any(
        digest((ROOT / n).read_bytes()) != h for n, h in plan["shared_sha256"].items()
    ):
        raise ValueError("公用统计、核验或计费函数与预登记不同")
    if set(results) != {s["custom_id"] for s in plan["slots"]}:
        raise ValueError("回执槽位不完整")
    for s in plan["slots"]:
        r = results[s["custom_id"]]
        if (r["custom_id"], r["corpus"], r["paper_id"], r["slot"]) != (
            s["custom_id"],
            s["corpus"],
            s["paper_id"],
            s["round"],
        ):
            raise ValueError("回执轮次或论文错配")
    v15 = {(r["corpus"], r["paper_id"], r["slot"]): r for r in results.values()}
    v1 = {tuple(k.split("/")): v for k, v in base.items()}
    if v1.keys() != v15.keys():
        raise ValueError("V1 与 V1.5 名单不配对")
    gates = read(HERE / "gates.json")
    choice = read(work / "gate_registration.json")["primary"]
    s = compute(
        read(work / "papers.json"),
        v1,
        v15,
        read(work / "early_ratings.json"),
        gates,
        choice=choice,
    )
    for name, e in ledger["groups"].items():
        raw = read(work / "groups" / name / "receipts.json")
        if sha(canonical(raw)) != e["receipt_sha256"] or any(
            results[k].get("response_id") != v.get("response_id")
            for k, v in raw.items()
        ):
            raise ValueError("逐批原始回执与账本或结果编号不同")
    bill = s["missing_and_cost"]["V1.5"]
    if Decimal(bill["known_batch_usd"]) != sum(
        Decimal(e["known_usd"]) for e in ledger["groups"].values()
    ):
        raise ValueError("逐笔费用与账本不符")
    ids = Counter(r["response_id"] for r in v15.values() if r.get("response_id"))
    s["execution"] = {
        "study_id": plan["study_id"],
        "requests": sum(e["requests"] for e in ledger["groups"].values()),
        "unique_response_ids": len(ids),
        "reused_ids": sum(n > 1 for n in ids.values()),
        "known_usd": bill["known_batch_usd"],
        "unknown_bills": bill["unknown_bills"],
        **{k: plan[k] for k in ("estimated_usd", "reserve_usd", "cap_usd")},
    }
    from .report import render

    dump(work / "summary.json", s)
    write_bytes(work / "report.md", render(s).encode())
    return s
