"""Every row of the bootstrap carries the same whole papers across all eight slots."""

from collections import defaultdict
from math import comb

import numpy as np

from evaluation.reliability_audit.statistics import bounded, divide, metric


class Panel:
    def __init__(self, papers, draws=10000, seed=20261211, weights=None):
        self.papers = papers
        if weights is None:
            weights = np.ones((draws + 1, len(papers)))
            rng = np.random.default_rng(seed)
            strata = defaultdict(list)
            for i, p in enumerate(papers):
                strata[p["edition"], p["tier"]].append(i)
            for key, idx in sorted(strata.items()):
                weights[1:, idx] = rng.multinomial(
                    len(idx), np.full(len(idx), 1 / len(idx)), size=draws
                )
        self.w = weights

    def sub(self, mask):
        return Panel(
            [p for p, ok in zip(self.papers, mask) if ok], weights=self.w[:, mask]
        )

    def mean(self, v):
        v = np.asarray(v, float)
        return divide(
            self.w @ np.nan_to_num(v, nan=0), self.w @ np.isfinite(v).astype(float)
        )


def prop(panel, x):
    v = np.asarray(x, float)
    out = bounded(panel, v, 0, 1)
    ok = np.isfinite(v)
    out.update(n=int(ok.sum()), events=int(np.nansum(v)), registered=len(v))
    return out


def interval_delta(a, b, da, db):
    left, right = a["missing_bounds"], b["missing_bounds"]
    return metric(
        da - db,
        (
            left[0] - right[1] if None not in (left[0], right[1]) else None,
            left[1] - right[0] if None not in (left[1], right[0]) else None,
        ),
    )


def binomial_upper(x, n, alpha=0.05):
    """One-sided Clopper–Pearson, P_p[X<=x]=alpha (no SciPy dependency)."""
    if not n:
        return None
    if x == n:
        return 1.0
    if not x:
        return 1 - alpha ** (1 / n)
    lo, hi = 0.0, 1.0
    for _ in range(65):
        mid = (lo + hi) / 2
        cdf = sum(comb(n, j) * mid**j * (1 - mid) ** (n - j) for j in range(x + 1))
        if cdf > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def quant(panel, x, q):
    x = np.asarray(x, float)
    idx = np.flatnonzero(np.isfinite(x))
    out = np.full(len(panel.w), np.nan)
    if not idx.size:
        return out
    idx = idx[np.argsort(x[idx], kind="stable")]
    c = np.cumsum(panel.w[:, idx], axis=1)
    n = c[:, -1]
    pos = (n - 1) * q
    lo = np.floor(pos)
    hi = np.ceil(pos)
    left = x[idx[np.argmax(c > lo[:, None], axis=1)]]
    right = x[idx[np.argmax(c > hi[:, None], axis=1)]]
    return np.where(n > 0, left + (pos - lo) * (right - left), np.nan)


def quant_metric(panel, x, q, lo, hi):
    x = np.asarray(x, float)
    # Worst-case quantiles obtained by assigning every unknown to the end of the scale.
    lower = float(np.quantile(np.where(np.isfinite(x), x, lo), q)) if len(x) else None
    upper = float(np.quantile(np.where(np.isfinite(x), x, hi), q)) if len(x) else None
    return metric(quant(panel, x, q), (lower, upper))
