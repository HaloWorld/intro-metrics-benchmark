from itertools import product

import numpy as np

from evaluation.reliability_audit.statistics import divide, metric

from .statistics import interval_delta


def auc(panel, x, recognized, kind):
    x = np.asarray(x)
    rec = np.asarray(recognized, bool)
    draws = len(panel.w)
    wins = np.zeros(draws)
    den = np.zeros(draws)
    registered = affected = 0
    ed = np.array([p["edition"] for p in panel.papers])
    tier = np.array([p["tier"] for p in panel.papers])
    for e in sorted(set(ed)):
        hi = (ed == e) & ((tier != "Reject") if kind == "accept" else (tier == "Oral"))
        lo = (ed == e) & (
            (tier == "Reject") if kind == "accept" else (tier == "Poster")
        )
        registered += int(hi.sum() * lo.sum())
        hr = int((hi & ~np.isfinite(x) & rec).sum())
        lr = int((lo & ~np.isfinite(x) & rec).sum())
        affected += int(hr * lo.sum() + lr * hi.sum() - hr * lr)
        ih = np.flatnonzero(hi & np.isfinite(x))
        il = np.flatnonzero(lo & np.isfinite(x))
        if not len(ih) or not len(il):
            continue
        # Score values are half-point means of at most four runs.
        diff = np.rint(x[ih, None] * 24) - np.rint(x[il] * 24)
        matrix = (diff > 0) + 0.5 * (diff == 0)
        wh, wl = panel.w[:, ih], panel.w[:, il]
        wins += ((wh @ matrix) * wl).sum(1)
        den += wh.sum(1) * wl.sum(1)
    values = divide(wins, den)
    n = int(den[0])
    w = wins[0]
    bounds = (
        (w / registered, (w + registered - n) / registered)
        if registered
        else (None, None)
    )
    rden = n + affected
    out = metric(values, bounds)
    out.update(
        registered_pairs=registered,
        valid_pairs=n,
        recognized_missing_pairs=affected,
        recognized_bounds=[float(w / rden), float((w + affected) / rden)]
        if rden
        else [None, None],
    )
    return out, values


def weighted_ranks(w, v):
    # Each tied value receives the midpoint rank of its replicated mass.
    order = np.argsort(v, kind="stable")
    sorted_v = v[order]
    starts = np.r_[0, 1 + np.flatnonzero(np.diff(sorted_v))]
    mass = np.add.reduceat(w[:, order], starts, axis=1)
    ranks = np.cumsum(mass, axis=1) - (mass - 1) / 2
    idx = np.searchsorted(sorted_v[starts], v)
    return ranks[:, idx]


def correlations(panel, x, human):
    ok = np.isfinite(x) & np.isfinite(human)
    ed = np.array([p["edition"] for p in panel.papers])
    totals = np.zeros((2, len(panel.w), 3))
    for e in sorted(set(ed[ok])):
        ix = np.flatnonzero(ok & (ed == e))
        xv = x[ix]
        yv = human[ix]
        for offset in range(0, len(panel.w), 500):
            sl = slice(offset, offset + 500)
            w = panel.w[sl][:, ix]
            n = w.sum(1)
            safe = np.maximum(n, 1)
            for j in (0, 1):
                a, b = (weighted_ranks(w, xv), weighted_ranks(w, yv)) if j else (xv, yv)
                ax = (w * a).sum(1) / safe
                by = (w * b).sum(1) / safe
                va = (w * (a - ax[:, None]) ** 2).sum(1)
                vb = (w * (b - by[:, None]) ** 2).sum(1)
                co = (w * (a - ax[:, None]) * (b - by[:, None])).sum(1)
                good = (va > 1e-10) & (vb > 1e-10)
                z = divide(co, np.sqrt(va * vb))
                totals[j, sl, 0] += np.where(good, z, 0) * n
                totals[j, sl, 1] += (va > 1e-10) * n
                totals[j, sl, 2] += (vb > 1e-10) * n
    result = {}
    for j, key in enumerate(("pearson", "spearman")):
        a, b, c = totals[j].T
        v = np.clip(divide(a, np.sqrt(b * c)), -1, 1)
        out = metric(v, (-1, 1) if not ok.all() else None)
        out.update(valid_papers=int(ok.sum()), registered=len(x))
        result[key] = (out, v)
    return result


def combine(items):
    measures, arr = zip(*items)
    v = np.mean(arr, axis=0)
    bounds = [
        float(np.mean(q)) if None not in q else None
        for q in zip(*(m["missing_bounds"] for m in measures))
    ]
    out = metric(v, bounds)
    for key in (
        "registered_pairs",
        "valid_pairs",
        "recognized_missing_pairs",
        "valid_papers",
        "registered",
    ):
        if key in measures[0]:
            out[key + "_mean"] = float(np.mean([m[key] for m in measures]))
    if "recognized_bounds" in measures[0]:
        out["recognized_bounds"] = [
            float(np.mean(q)) if None not in q else None
            for q in zip(*(m["recognized_bounds"] for m in measures))
        ]
    return out, v


def external(panel, readings, human):
    # Each item is (total score, paper mask of recognized-exclusions in its underlying slots).
    groups = {
        "k1_a": [f"a{i}" for i in range(1, 5)],
        "k1_b": [f"b{i}" for i in range(1, 5)],
        "k3_a": ["k3a"],
        "k3_b": ["k3b"],
        "k4_a": ["k4a"],
        "k4_b": ["k4b"],
    }
    for k in (1, 3, 4):
        groups[f"k{k}_mean"] = groups[f"k{k}_a"] + groups[f"k{k}_b"]
    cache = {}
    all_true = np.ones(len(panel.papers), bool)

    def assess(name, mask):
        key = name, mask.tobytes()
        if key not in cache:
            score, rec = readings[name]
            x = np.where(mask, score, np.nan)
            cache[key] = {
                metric_name: auc(panel, x, rec, metric_name)
                for metric_name in ("accept", "oral")
            }
            cache[key].update(correlations(panel, x, human))
        return cache[key]

    metrics = ("accept", "oral", "pearson", "spearman")
    out = {k: {"levels": {}, "delta": {}} for k in metrics}
    for m in metrics:
        for k, ks in groups.items():
            out[m]["levels"][k] = combine([assess(label, all_true)[m] for label in ks])[
                0
            ]
        out[m]["individual_k1"] = {
            n: assess(n, all_true)[m][0] for n in groups["k1_mean"]
        }
    compares = {}
    for k in (3, 4):
        for side in ("a", "b", "mean"):
            compares[f"k{k}_{side}-k1"] = list(
                product(groups[f"k{k}_{side}"], groups["k1_mean"])
            )
        compares[f"k{k}_b-a"] = [(f"k{k}b", f"k{k}a")]
    compares["k4-k3"] = [("k4a", "k3a"), ("k4b", "k3b")]
    for name, pairs in compares.items():
        diffs = {m: [] for m in metrics}
        for new, old in pairs:
            common = np.isfinite(readings[new][0]) & np.isfinite(readings[old][0])
            a, b = assess(new, common), assess(old, common)
            for m in metrics:
                u, ua = a[m]
                v, va = b[m]
                d = interval_delta(u, v, ua, va)
                diffs[m].append((d, ua - va))
        for m in metrics:
            out[m]["delta"][name] = combine(diffs[m])[0]
    return out
