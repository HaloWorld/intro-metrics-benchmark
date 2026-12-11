"""Paper-weighted, same-edition estimates with study-fixed folds and paired resampling."""

from collections import Counter
from statistics import mean
from zlib import crc32
import numpy as np
from .. import statistics as st
from ..stage1 import evaluation as base
from ..stage1.protocol import AXES, DIMS

METHODS = ("equal", "dual_track_60_40", "direct", "oof_ridge", "oof_ridge_plus_risks")
VALUES = ("originality", "importance", "community_value", "prior_work_context")
SUPPORT = ("claim_support", "experimental_soundness", "clarity")
LEVEL = {"none": 0, "minor": 1, "major": 2, "uncertain": np.nan}


def dual(record):
    scores = record["dimensions"]
    return 0.6 * mean(scores[d]["score"] for d in VALUES) + 0.4 * mean(
        scores[d]["score"] for d in SUPPORT
    )


def features(a, risks=False):
    return [a["dimensions"][d]["score"] for d in DIMS] + (
        [LEVEL[a["risks"][x]["level"]] for x in AXES] if risks else []
    )


def score_maps(group, records):
    scores = {rep: {} for rep in ("r1", "r2")}
    fits = {}
    for rep in scores:
        for p in group:
            k = p["blind_id"]
            a = records[rep].get(k)
            if a:
                scores[rep][k] = {
                    "equal": mean(features(a)),
                    "dual_track_60_40": dual(a),
                    "direct": a["overall"],
                }
    for method, extra in [("oof_ridge", False), ("oof_ridge_plus_risks", True)]:
        values = {r: {k: features(records[r][k], extra) for k in scores[r]} for r in scores}
        a, b, fits[method] = base.oof(group, values["r1"], values["r2"])
        for rep, m in (("r1", a), ("r2", b)):
            for k, v in m.items():
                scores[rep][k][method] = v
    return scores, fits


def high_contrast(group, maps):
    grouped = {k: [] for k in maps}
    weights_by_ed = {}
    for ed, rows in st.by_edition(
        [p for p in group if p["tier"] in ("Oral", "Spotlight", "Poster")]
    ).items():
        flags = [p["tier"] != "Poster" for p in rows]
        w = st.bootstrap([p["tier"] for p in rows], st.SEED + crc32(ed.encode()))
        for k, m in maps.items():
            a, n = st.auc([m[p["blind_id"]] for p in rows], flags, w)
            grouped[k].append((a, n))
        weights_by_ed[ed] = n
    metrics = {k: st.combine(v) for k, v in grouped.items()}
    if set(maps) == {"reference", "treatment"}:
        metrics["delta"] = metrics["treatment"] - metrics["reference"]
    return {k: st.estimate(v) for k, v in metrics.items()}, sum(weights_by_ed.values())


def single(group, m):
    g = [p for p in group if p["blind_id"] in m]
    s = st.model_metrics([dict(p, scores={"x": m[p["blind_id"]]}) for p in g], ["x"])[
        "pooled_within_edition"
    ]
    h, n = high_contrast(g, {"x": m})
    return {
        "n": len(g),
        "total": len(group),
        "n_high_pairs": n,
        "rho_mean": s["arms"]["x"]["rho_mean"],
        "rho_one": s["arms"]["x"]["rho_one_reviewer"],
        "auc": s["arms"]["x"]["auc"],
        "full_denominator_auc": base.full_auc_bounds(group, m),
        "high_auc": h["x"],
    }


def contrast(group, ref, new):
    rows = [p for p in group if p["blind_id"] in ref and p["blind_id"] in new]
    s = base.paired(rows, ref, new)["pooled"]
    h, n = high_contrast(rows, {"reference": ref, "treatment": new})
    return {
        "n": len(rows),
        "n_high_pairs": n,
        "rho_mean": s["delta"]["rho_mean"],
        "rho_one": s["delta"]["rho_one_reviewer"],
        "auc": s["delta"]["auc"],
        "high_auc": h["delta"],
    }


def transfer(train, test, records, alpha, risks=False):
    if {p["family"] for p in train} & {p["family"] for p in test}:
        raise ValueError("transfer family overlap")
    tr = [p for p in train if p["blind_id"] in records]
    te = [p["blind_id"] for p in test if p["blind_id"] in records]
    if len(tr) < 2:
        return {"training_n": len(tr), "test_n": len(te), "metrics": None}
    x = np.asarray([features(records[p["blind_id"]], risks) for p in tr], float)
    y = np.asarray([mean(p["ratings"]) for p in tr])
    counts = np.isfinite(x).sum(axis=0)
    center = np.divide(np.nansum(x, axis=0), counts, out=np.zeros(x.shape[1]), where=counts > 0)
    x = np.where(np.isfinite(x), x, center)
    sd = x.std(axis=0)
    sd[sd < 1e-10] = 1
    z = (x - center) / sd
    beta = np.linalg.solve(z.T @ z + alpha * np.eye(z.shape[1]), z.T @ (y - y.mean()))
    pred = {}
    for k in te:
        v = np.asarray(features(records[k], risks), dtype=float)
        pred[k] = float(y.mean() + ((np.where(np.isfinite(v), v, center) - center) / sd) @ beta)
    return {
        "training_n": len(tr),
        "test_n": len(te),
        "alpha": alpha,
        "training_ids": [p["blind_id"] for p in tr],
        "predictions": pred,
        "center": center.tolist(),
        "scale": sd.tolist(),
        "intercept": float(y.mean()),
        "beta": beta.tolist(),
        "metrics": single(test, pred),
    }


def correlations(group, mapping):
    series = []
    for ed, g in st.by_edition(group).items():
        g = [p for p in g if p["blind_id"] in mapping]
        if len(g) < 3:
            continue
        arr = st.rank_correlation(
            [[(mapping[p["blind_id"]], mean(p["ratings"]))] for p in g],
            st.bootstrap([p["tier"] for p in g], st.SEED + crc32(ed.encode())),
        )
        series.append((arr, len(g)))
    return {"n": sum(p["blind_id"] in mapping for p in group), **st.estimate(st.combine(series))}


def calibration(group, records):
    g = [p for p in group if p["blind_id"] in records]
    dims = {}
    risk = {}
    for d in DIMS:
        vals = {p["blind_id"]: records[p["blind_id"]]["dimensions"][d]["score"] for p in g}
        dims[d] = {"distribution": base.distribution(vals.values()), "rho_mean": correlations(g, vals)}
    for axis in AXES:
        vals = {p["blind_id"]: records[p["blind_id"]]["risks"][axis]["level"] for p in g}
        counts = Counter(vals.values())
        risk[axis] = {
            "counts": {lv: counts[lv] for lv in LEVEL},
            "rates": {lv: counts[lv] / len(g) if g else None for lv in LEVEL},
            "rho_mean": correlations(g, {k: LEVEL[v] for k, v in vals.items() if v != "uncertain"}),
        }
    ordered = {}
    for tier in ("Reject", "Poster", "Spotlight", "Oral"):
        part = [records[p["blind_id"]] for p in g if p["tier"] == tier]
        vals = {d: mean(x["dimensions"][d]["score"] for x in part) if part else None for d in DIMS}
        vals.update(
            n=len(part),
            equal=mean(mean(features(x)) for x in part) if part else None,
            dual_track_60_40=mean(dual(x) for x in part) if part else None,
            direct=mean(x["overall"] for x in part) if part else None,
        )
        ordered[tier] = vals
    monotone = {}
    for key in (*DIMS, "equal", "dual_track_60_40", "direct"):
        observed = [v[key] for v in ordered.values() if v["n"]]
        monotone[key] = (
            all(b >= a for a, b in zip(observed, observed[1:])) if len(observed) >= 2 else None
        )
    any_major = sum(
        any(v["level"] == "major" for v in records[p["blind_id"]]["risks"].values()) for p in g
    )
    return {
        "scored": len(g),
        "dimensions": dims,
        "risks": risk,
        "any_major": st.proportion(any_major, len(g)),
        "tier_means": ordered,
        "monotone_over_observed_tiers": monotone,
    }


def paired_calibration(group, historical, current):
    ids = [p["blind_id"] for p in group if p["blind_id"] in historical and p["blind_id"] in current]
    if not ids:
        return {"n": 0}
    result = {"n": len(ids)}
    for label, records in (("historical_B", historical), ("current", current)):
        reads = [records[k] for k in ids]
        result[label] = {
            "dimensions": {d: mean(x["dimensions"][d]["score"] for x in reads) for d in VALUES},
            "any_major": mean(any(v["level"] == "major" for v in x["risks"].values()) for x in reads),
        }
    return result
