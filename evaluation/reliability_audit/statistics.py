"""All uncertainty uses paired resampling of whole papers within fixed strata."""

from collections import Counter, defaultdict
from itertools import combinations

import numpy as np

from .cohorts import CCF, SEED, TIERS
from .protocol import DIMS, REASONS, RUNS

B = 10_000
D = ("total", *DIMS)
Q = (0.10, 0.25, 0.50, 0.75, 0.90)


def divide(a, b):
    a, b = np.broadcast_arrays(np.asarray(a, dtype=float), np.asarray(b, dtype=float))
    return np.divide(a, b, out=np.full(a.shape, np.nan), where=b != 0)


class Panel:
    def __init__(self, papers, draws=B):
        self.papers = papers
        self.n = len(papers)
        self.w = np.ones((draws + 1, len(papers)))
        strata = defaultdict(list)
        for i, p in enumerate(papers):
            strata[
                (
                    p["corpus"],
                    p["type"],
                    p["tier"],
                    p["edition"] if p["corpus"] == "screen" else "",
                )
            ].append(i)
        rng = np.random.default_rng(SEED)
        for key, ix in sorted(strata.items()):
            self.w[1:, ix] = rng.multinomial(
                len(ix), np.full(len(ix), 1 / len(ix)), size=draws
            )
        self.size = len(self.w)

    def mean(self, v):
        v = np.array(v, dtype=float)
        return divide(
            self.w @ np.nan_to_num(v, nan=0), self.w @ np.isfinite(v).astype(float)
        )

    def quant(self, v, q):
        v = np.asarray(v, dtype=float)
        ix = np.flatnonzero(np.isfinite(v))
        if not len(ix):
            return np.full(self.size, np.nan)
        ix = ix[np.argsort(v[ix], kind="stable")]
        c = np.cumsum(self.w[:, ix], axis=1)
        pos = np.argmax(c >= q * c[:, -1, None], axis=1)
        return np.where(c[:, -1] > 0, v[ix][pos], np.nan)


def finite(x):
    return float(x) if np.isfinite(x) else None


def metric(v, bounds=None):
    v = np.asarray(v, dtype=float)
    reps = v[1:][np.isfinite(v[1:])]
    ci = (
        [float(x) for x in np.quantile(reps, [0.025, 0.975])]
        if len(reps) and np.isfinite(v[0])
        else [None, None]
    )
    return {
        "estimate": finite(v[0]),
        "ci95": ci,
        "bootstrap_valid": len(reps),
        "missing_bounds": [finite(x) if x is not None else None for x in bounds]
        if bounds is not None
        else [finite(v[0]), finite(v[0])],
    }


def bounded(panel, v, lo, hi, transform=lambda x: x):
    v = np.asarray(v, dtype=float)
    a = np.where(np.isfinite(v), v, lo)
    b = np.where(np.isfinite(v), v, hi)
    bounds = (transform(np.mean(a)), transform(np.mean(b))) if len(v) else (None, None)
    return metric(transform(panel.mean(v)), bounds)


def coverage(papers, slots, required=None):
    reasons = Counter()
    slot_reasons = Counter()
    attempted = valid = 0
    for p in papers:
        regs = [
            p["scores"].get(s, {"status": "pending", "attempted": False})
            for s in slots(p)
        ]
        attempted += any(r.get("attempted", True) for r in regs)
        ok = sum(r["status"] == "valid" for r in regs)
        valid += ok >= (required if required is not None else len(regs))
        failed = [r for r in regs if r["status"] != "valid"]
        keys = [r["status"] for r in failed] + [
            "citation_redaction" for r in failed if r.get("redaction")
        ]
        reasons.update(set(keys))
        slot_reasons.update(keys)
    names = (*REASONS, "citation_redaction", "dependency_missing", "pending")
    return {
        "N_registered": len(papers),
        "N_attempted": int(attempted),
        "N_valid": int(valid),
        "missing_papers": {k: reasons[k] for k in names},
        "missing_slots": {k: slot_reasons[k] for k in names},
    }


def vector(p, s):
    rec = p["scores"].get(s, {})
    return (
        [rec["total"], *rec["dims"]] if rec.get("status") == "valid" else [np.nan] * 5
    )


def runs(p):
    return RUNS[p["corpus"]]


def cube(papers):
    arr = np.full((len(papers), 3, 5), np.nan)
    for i, p in enumerate(papers):
        for j, s in enumerate(runs(p)):
            arr[i, j] = vector(p, s)
    return arr


def rowmean(a):
    return divide(np.nansum(a, axis=1), np.isfinite(a).sum(axis=1))


def icc(panel, y):
    n = np.isfinite(y).sum(1)
    use = n >= 2
    n = np.where(use, n, 0)
    m = np.nan_to_num(rowmean(y))
    ss = np.nansum((y - m[:, None]) ** 2, axis=1) * use
    w = panel.w
    total = w @ n
    papers = w @ use.astype(float)
    ssb = w @ (n * m * m) - divide((w @ (n * m)) ** 2, total)
    msb = divide(ssb, papers - 1)
    msw = divide(w @ ss, total - papers)
    k0 = divide(total - divide(w @ (n * n), total), papers - 1)
    vals = np.where(papers >= 2, divide(msb - msw, msb + (k0 - 1) * msw), np.nan)
    incomplete = any(
        sum(np.isfinite(yi)) != len(runs(p)) for yi, p in zip(y, panel.papers)
    )
    return metric(vals, (-1, 1) if incomplete else None)


def stability(panel, hist):
    papers = panel.papers
    a = cube(papers)
    out = {"coverage": coverage(papers, runs, 2), "metrics": {}}
    m = out["metrics"]
    pairs = list(combinations(range(3), 2))
    allowed = np.array(
        [[j < len(runs(p)) for i, j in pairs] for p in papers], dtype=bool
    ).reshape(len(papers), 3)
    x = np.stack([a[:, i] for i, j in pairs], axis=1)
    y = np.stack([a[:, j] for i, j in pairs], axis=1)
    delta = np.abs(x - y)
    ok = np.isfinite(delta[:, :, 0])
    expected = allowed.sum(1)

    def pairmetric(name, v, lo, hi, fun=lambda x: x):
        v = np.where(ok, v, np.nan)
        missing = expected - ok.sum(1)
        lb = divide(np.nansum(v, axis=1) + missing * lo, expected)
        ub = divide(np.nansum(v, axis=1) + missing * hi, expected)
        m[name] = metric(
            fun(panel.mean(rowmean(v))),
            (fun(lb.mean()), fun(ub.mean())) if len(papers) else (None, None),
        )

    for k, d in enumerate(D):
        mx = 16 if k == 0 else 4
        pairmetric(d + "/SEM", delta[:, :, k] ** 2 / 2, 0, mx**2 / 2, np.sqrt)
        for t in [0.5, 1, 1.5] if k == 0 else [0.5, 1]:
            pairmetric(d + f"/jump_ge_{t:g}", delta[:, :, k] >= t, 0, 1)
        if k > 0:
            pairmetric(d + "/cross_2", (x[:, :, k] >= 2) != (y[:, :, k] >= 2), 0, 1)
    pairmetric("total/MPAD", delta[:, :, 0], 0, 16)
    pairmetric("total/equal", delta[:, :, 0] == 0, 0, 1)
    pairmetric(
        "floor_flip", (x[:, :, 1:] >= 2).all(2) != (y[:, :, 1:] >= 2).all(2), 0, 1
    )
    l1 = delta[:, :, 1:].sum(2)
    pairmetric("cancellation", (delta[:, :, 0] == 0) & (l1 > 0), 0, 1)
    equal_pairs = panel.mean(rowmean(np.where(ok, delta[:, :, 0] == 0, np.nan)))
    canceled = panel.mean(
        rowmean(np.where(ok, (delta[:, :, 0] == 0) & (l1 > 0), np.nan))
    )
    m["cancellation_given_total_equal"] = metric(
        divide(canceled, equal_pairs), (0, 1) if (allowed & ~ok).any() else None
    )
    for level in np.arange(0, 16.5, 0.5):
        pairmetric(f"L1/{level:g}", l1 == level, 0, 1)
    m["total/ICC1_1"] = icc(panel, a[:, :, 0])

    def percentile(v):
        bins = np.r_[0, np.cumsum(hist)] * 100 / sum(hist)
        return bins[np.nan_to_num(v * 2).astype(int)]

    shifts = np.where(
        ok, np.abs(percentile(x[:, :, 0]) - percentile(y[:, :, 0])), np.nan
    )
    # Draw a paper uniformly, then draw one of its available pairs uniformly.
    for q in (0.5, 0.75, 0.9):
        support = np.unique(shifts[np.isfinite(shifts)])
        vals = np.full(panel.size, np.nan)
        if len(support):
            cumulative = np.column_stack(
                [
                    panel.mean(rowmean(np.where(ok, shifts <= v, np.nan)))
                    for v in support
                ]
            )
            idx = np.argmax(cumulative >= q - 1e-12, axis=1)
            vals = np.where(np.isfinite(cumulative[:, -1]), support[idx], np.nan)
        m[f"percentile_shift/P{int(q * 100)}"] = metric(
            vals, (0, 100) if (allowed & ~ok).any() else None
        )
    if papers and all(p["corpus"] == "ccf_dev" for p in papers):
        flips = []
        for t in (7.5, 8, 8.5):
            v = (x[:, :, 0] >= t) != (y[:, :, 0] >= t)
            flips.append(v)
            pairmetric(f"cross_ccf/{t:g}", v, 0, 1)
        pairmetric("cross_ccf/any", np.any(flips, axis=0), 0, 1)
    return out


def contrasts(corpus):
    return (
        ("Accept-Reject", "Oral-Poster", "ordinal")
        if corpus == "screen"
        else ("C-outside", "B-C", "A-B", "ordinal")
    )


def auc(panel, scores, kind):
    y = np.asarray(scores, dtype=float)
    p = panel.papers
    ranks = TIERS if p and p[0]["corpus"] == "screen" else CCF
    tier = np.array([ranks.index(r["tier"]) for r in p])
    editions = np.array([r["edition"] if r["corpus"] == "screen" else "all" for r in p])
    hi_lo = {
        "Accept-Reject": ([1, 2, 3], [0]),
        "Oral-Poster": ([3], [1]),
        "C-outside": ([1], [0]),
        "B-C": ([2], [1]),
        "A-B": ([3], [2]),
    }
    comparisons = (
        [(list(range(i + 1, len(ranks))), [i]) for i in range(len(ranks) - 1)]
        if kind == "ordinal"
        else [hi_lo[kind]]
    )
    wins = np.zeros(panel.size)
    ties = wins.copy()
    valid = wins.copy()
    possible = wins.copy()
    for edition in np.unique(editions):
        for high, low in comparisons:
            h = (editions == edition) & np.isin(tier, high)
            l = (editions == edition) & np.isin(tier, low)
            if not h.any() or not l.any():
                continue
            possible += panel.w[:, h].sum(1) * panel.w[:, l].sum(1)
            hi = np.flatnonzero(h & np.isfinite(y))
            lo = np.flatnonzero(l & np.isfinite(y))
            if not len(hi) or not len(lo):
                continue
            lo = lo[np.argsort(y[lo], kind="stable")]
            cum = np.column_stack(
                [np.zeros(panel.size), np.cumsum(panel.w[:, lo], axis=1)]
            )
            left = cum[:, np.searchsorted(y[lo], y[hi], "left")]
            equal = cum[:, np.searchsorted(y[lo], y[hi], "right")] - left
            hw = panel.w[:, hi]
            wins += (hw * (left + equal * 0.5)).sum(1)
            ties += (hw * equal).sum(1)
            valid += hw.sum(1) * cum[:, -1]

    def calc(v):
        bounds = (
            divide(v[0], possible[0]),
            divide(v[0] + possible[0] - valid[0], possible[0]),
        )
        arr = divide(v, valid)
        return metric(arr, bounds), arr

    val, draws = calc(wins)
    tie, _ = calc(ties)
    return {
        "AUC": val,
        "tie_fraction": tie,
        "N_comparable_pairs": int(possible[0]),
        "N_valid_pairs": int(valid[0]),
    }, draws


def grade_distribution(panel, y, maximum=16):
    out = {"mean": bounded(panel, y, 0, maximum)}
    for q in Q:
        low = panel.quant(np.where(np.isnan(y), 0, y), q)[0]
        high = panel.quant(np.where(np.isnan(y), maximum, y), q)[0]
        out[f"Q{int(q * 100)}"] = metric(panel.quant(y, q), (low, high))
    return out


def external(papers, draws):
    corpus = papers[0]["corpus"]
    slots = runs(papers[0])
    panel = Panel(papers, draws)
    a = cube(papers)
    out = {
        "rounds": {},
        "tier_distributions": {},
        "paired_round_differences": {},
        "range": {},
    }
    per = {}
    for j, s in enumerate(slots):
        result = {"coverage": coverage(papers, lambda p, s=s: [s]), "contrasts": {}}
        for c in contrasts(corpus):
            measured, v = auc(panel, a[:, j, 0], c)
            tiers_in_contrast = {
                "Accept-Reject": TIERS,
                "Oral-Poster": ("Oral", "Poster"),
                "A-B": ("A", "B"),
                "B-C": ("B", "C"),
                "C-outside": ("C", "outside"),
            }.get(c, TIERS if corpus == "screen" else CCF)
            measured["coverage"] = coverage(
                [p for p in papers if p["tier"] in tiers_in_contrast],
                lambda p, s=s: [s],
            )
            result["contrasts"][c] = measured
            per[s, c] = v
        out["rounds"][s] = result
    for t in TIERS if corpus == "screen" else CCF:
        group = [p for p in papers if p["tier"] == t]
        sub = Panel(group, draws)
        out["tier_distributions"][t] = {
            s: {
                "coverage": coverage(group, lambda p, s=s: [s]),
                "metrics": grade_distribution(
                    sub, np.array([vector(p, s)[0] for p in group])
                ),
            }
            for s in slots
        }
    for c in contrasts(corpus):
        arrays = np.vstack([per[s, c] for s in slots])
        partial = any(np.isnan(a[:, j, 0]).any() for j in range(len(slots)))
        out["range"][c] = {
            "coverage": coverage(papers, lambda p: slots),
            "metric": metric(
                np.max(arrays, axis=0) - np.min(arrays, axis=0),
                (0, 1) if partial else None,
            ),
        }
        for i, j in combinations(range(len(slots)), 2):
            valid = np.isfinite(a[:, [i, j], 0]).all(1)
            vi = auc(panel, np.where(valid, a[:, i, 0], np.nan), c)[1]
            vj = auc(panel, np.where(valid, a[:, j, 0], np.nan), c)[1]
            out["paired_round_differences"][f"{c}/{slots[j]}-{slots[i]}"] = {
                "coverage": coverage(papers, lambda p, pair=(slots[i], slots[j]): pair),
                "metric": metric(vj - vi, (-1, 1) if not valid.all() else None),
            }
    return out
