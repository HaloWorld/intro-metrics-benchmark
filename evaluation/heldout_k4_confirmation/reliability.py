import numpy as np

from evaluation.reliability_audit.statistics import bounded, divide, metric

from .protocol import DIMS
from .statistics import binomial_upper, prop


def aggregate(scores, k, minimum):
    """scores[n,4,5] contains total first. Integer half-points preserve exact ties."""
    part = scores[:, :k]
    valid = np.isfinite(part[:, :, 0])
    n = valid.sum(1)
    ticks = np.rint(2 * np.nan_to_num(part)).astype(int)
    sums = ticks.sum(1)
    ok = n >= minimum
    av = np.where(ok[:, None], sums / (2 * np.maximum(n, 1)[:, None]), np.nan)
    hard = sums[:, 1:] < 2 * 2 * n[:, None]
    band = np.where(ok, np.minimum(2, hard.sum(1)), np.nan)
    distance = np.abs(ticks[:, :, 1:] * n[:, None, None] - sums[:, None, 1:]).sum(2)
    medoid = np.argmin(np.where(valid, distance, 10**7), axis=1)
    idx = np.arange(len(n))
    representative = np.where(ok[:, None], part[idx, medoid], np.nan)
    low = np.where(valid[:, :, None], ticks[:, :, 1:], 100).min(1)
    high = np.where(valid[:, :, None], ticks[:, :, 1:], -100).max(1)
    flags = ((high - low) >= 2) | ((low < 4) & (high >= 4))
    total_span = (
        np.where(valid, ticks[:, :, 0], -100).max(1)
        - np.where(valid, ticks[:, :, 0], 100).min(1)
    ) / 2
    return {
        "avg": av,
        "hard": np.where(ok[:, None], hard, np.nan),
        "band": band,
        "ok": ok,
        "n": n,
        "sums": sums,
        "medoid": np.where(ok, medoid, -1),
        "representative": representative,
        "warning": np.where(ok[:, None], flags, np.nan),
        "total_span": np.where(ok, total_span, np.nan),
    }


def curve(panel, a, b):
    av, bv = a["avg"][:, 0], b["avg"][:, 0]
    ok = a["ok"] & b["ok"]
    diff = bv - av
    d2 = diff**2 / 2
    sem = bounded(panel, d2, 0, 128, np.sqrt)
    half = bounded(panel, d2, 0, 128, lambda v: 1.96 * np.sqrt(v))
    mpad = bounded(panel, abs(diff), 0, 16)
    avg = (av + bv) / 2
    count = panel.w @ ok.astype(float)
    within = panel.mean(d2)
    between = divide(
        2 * np.maximum(0, panel.mean(avg**2) - panel.mean(avg) ** 2) * count, count - 1
    )
    icc = divide(between - within, between + within)
    icc[count < 2] = np.nan
    ans = {
        "registered": len(ok),
        "paired": int(ok.sum()),
        "a_available": prop(panel, a["ok"]),
        "b_available": prop(panel, b["ok"]),
        "sem": sem,
        "halfwidth": half,
        "mpad": mpad,
        "icc": metric(icc, (-1, 1) if not ok.all() else None),
    }
    numerator = abs(b["sums"][:, 0] * a["n"] - a["sums"][:, 0] * b["n"])
    den = a["n"] * b["n"]
    for threshold, tick in (("jump_0.5", 1), ("jump_1", 2)):
        m = prop(panel, np.where(ok, numerator >= tick * den, np.nan))
        x, n = m["events"], m["n"]
        m.update(
            exact_upper95=binomial_upper(x, n),
            all_missing_jump_upper95=binomial_upper(x + len(ok) - n, len(ok)),
        )
        ans[threshold] = m
    ans["band_flip"] = prop(panel, np.where(ok, a["band"] != b["band"], np.nan))
    ans["dimension_flip"] = {
        d: prop(panel, np.where(ok, a["hard"][:, j] != b["hard"][:, j], np.nan))
        for j, d in enumerate(DIMS)
    }
    return ans


def medoid_analysis(panel, a, b):
    output = {}
    for lab, g in (("a", a), ("b", b)):
        ok = g["ok"]
        rep = g["representative"]
        rhard = rep[:, 1:] < 2
        rb = np.minimum(2, rhard.sum(1))

        def binary(v, ok=ok):
            return prop(panel, np.where(ok, v, np.nan))

        output[lab] = {
            "available": int(ok.sum()),
            "same_advice": binary(rb == g["band"]),
            "same_all_dimension_sides": binary((rhard == g["hard"]).all(1)),
            "same_side_by_dimension": {
                d: binary(rhard[:, j] == g["hard"][:, j]) for j, d in enumerate(DIMS)
            },
            "absolute_total_difference": bounded(
                panel, abs(rep[:, 0] - g["avg"][:, 0]), 0, 16
            ),
            "mean_vector_l1": bounded(
                panel, abs(rep[:, 1:] - g["avg"][:, 1:]).sum(1), 0, 16
            ),
            "warning_any": binary((g["warning"] == 1).any(1)),
            "warning_per_dimension": {
                d: binary(g["warning"][:, j]) for j, d in enumerate(DIMS)
            },
            "total_range_ge1": binary(g["total_span"] >= 1),
        }
    ok = a["ok"] & b["ok"]
    displayed = [np.minimum(2, (g["representative"][:, 1:] < 2).sum(1)) for g in (a, b)]
    output["displayed_band_flip"] = prop(
        panel, np.where(ok, displayed[0] != displayed[1], np.nan)
    )
    return output
