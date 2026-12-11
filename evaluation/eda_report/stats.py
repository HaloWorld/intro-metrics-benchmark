"""Small deterministic NumPy implementations for tied scores and masked observations."""

from __future__ import annotations

import numpy as np

SEED = 20261210


def ranks(a):
    a = np.asarray(a)
    _, inverse, counts = np.unique(a, return_inverse=True, return_counts=True)
    return (np.cumsum(counts) - (counts - 1) / 2)[inverse]


def z(a):
    a = np.asarray(a, float)
    s = a.std(axis=0)
    return (a - a.mean(axis=0)) / np.where(s > 1e-12, s, 1)


def corr(a, b, rank=False):
    a, b = np.asarray(a, float), np.asarray(b, float)
    keep = np.isfinite(a) & np.isfinite(b)
    a, b = a[keep], b[keep]
    if len(a) < 3 or np.ptp(a) < 1e-10 or np.ptp(b) < 1e-10:
        return np.nan
    if rank:
        a, b = ranks(a), ranks(b)
    return float(np.mean(z(a) * z(b)))


def residual(y, x):
    x = np.column_stack((np.ones(len(y)), x))
    return y - x @ np.linalg.lstsq(x, y, rcond=None)[0]


def indicators(groups):
    g = np.array(groups)
    return (g[:, None] == np.unique(g)[None, 1:]).astype(float)


def partial(x, y, strata, ordinal=False):
    # Rank the dimensions and ordinal response for CCF before residualization.
    x, y = np.asarray(x), np.asarray(y)
    if ordinal:
        x, y = np.column_stack([ranks(v) for v in x.T]), ranks(y)
    results = []
    for j in range(x.shape[1]):
        controls = np.column_stack((np.delete(x, j, axis=1), indicators(strata)))
        a, b = residual(x[:, j], controls), residual(y, controls)
        r = corr(a, b)
        gain = r**2 * np.var(b) / np.var(y) if np.var(y) else np.nan
        results.append((r, gain))
    return results


def wilson(npos, n):
    if n == 0:
        return (np.nan, np.nan)
    p, q = npos / n, 1.95996398454
    m = (p + q * q / (2 * n)) / (1 + q * q / n)
    h = q * np.sqrt(p * (1 - p) / n + q * q / (4 * n * n)) / (1 + q * q / n)
    return (max(0.0, m - h), min(1.0, m + h))


def pair_index(y, strata):
    y, s = np.asarray(y), np.asarray(strata)
    return np.where((y[:, None] > y[None, :]) & (s[:, None] == s[None, :]))


def concord(scores, y, strata):
    s = np.round(np.asarray(scores, float), 10)
    i, j = pair_index(y, strata)
    ok = np.isfinite(s[i]) & np.isfinite(s[j])
    d = s[i[ok]] - s[j[ok]]
    wins = float((d > 0).sum() + 0.5 * (d == 0).sum())
    n, total = len(d), len(i)
    return (
        wins / n if n else np.nan,
        n,
        total,
        wins / total if total else np.nan,
        (wins + total - n) / total if total else np.nan,
    )


def auc_interval(scores, y, strata, reps=1200):
    s, y, g = np.asarray(scores), np.asarray(y), np.asarray(strata)
    cells = [np.flatnonzero((g == a) & (y == b)) for a in np.unique(g) for b in np.unique(y[g == a])]
    rng = np.random.default_rng(SEED)
    vals = []
    for _ in range(reps):
        ix = np.concatenate([rng.choice(c, len(c)) for c in cells])
        vals.append(concord(s[ix], y[ix], g[ix])[0])
    return np.nanquantile(vals, [0.025, 0.975])


def pca(a, perms=250):
    a = np.asarray(a, float)
    active = a.std(0) > 1e-10
    x = z(a[:, active])
    u, s, v = np.linalg.svd(x, full_matrices=False)
    for j in range(len(s)):
        anchor = v[j].sum() if j == 0 else v[j, np.argmax(abs(v[j]))]
        if anchor < 0:
            v[j] *= -1
            u[:, j] *= -1
    var = s * s / len(a)
    loads = np.full((a.shape[1], len(s)), np.nan)
    loads[active] = v.T * np.sqrt(var)
    rng = np.random.default_rng(SEED)
    null = []
    for _ in range(perms):
        mat = np.column_stack([rng.permutation(c) for c in x.T])
        null.append(np.linalg.svd(mat, compute_uv=False) ** 2 / len(a))
    return dict(
        ratio=var / var.sum(),
        loads=loads,
        pcs=u * s,
        active=active,
        eig=var,
        null=np.quantile(null, 0.95, axis=0),
    )


def distance(x):
    x = np.asarray(x)
    return np.sqrt(np.maximum(((x[:, None] - x[None, :]) ** 2).sum(-1), 0))


def hierarchy(dist, method="average", cuts=()):
    """Ward.D2 Lance–Williams update on squared Euclidean distances, or UPGMA."""
    n = len(dist)
    d = np.array(dist, dtype=float, copy=True)
    if method == "ward":
        d **= 2
    np.fill_diagonal(d, np.inf)
    leaves = {i: [i] for i in range(n)}
    snapshots = {}

    def cut():
        if len(leaves) in cuts:
            lab = np.empty(n, int)
            for g, mem in enumerate(leaves.values()):
                lab[mem] = g
            snapshots[len(leaves)] = lab

    cut()
    while len(leaves) > 1:
        i, j = sorted(np.unravel_index(np.argmin(d), d.shape))
        ai, aj = len(leaves[i]), len(leaves[j])
        others = np.array([k for k in leaves if k not in (i, j)], int)
        di, dj = d[i, others], d[j, others]
        if method == "ward":
            nk = np.array([len(leaves[k]) for k in others])
            updated = ((ai + nk) * di + (aj + nk) * dj - nk * d[i, j]) / (ai + aj + nk)
        else:
            updated = (ai * di + aj * dj) / (ai + aj)
        d[i, others] = d[others, i] = np.maximum(0, updated)
        d[j, :] = d[:, j] = np.inf
        leaves[i] += leaves.pop(j)
        cut()
    return next(iter(leaves.values())), snapshots


def kmeans(x, k, seed, starts=16):
    best, best_cost = None, np.inf
    rng = np.random.default_rng(seed)
    for _ in range(starts):
        centers = [x[rng.integers(len(x))]]
        for __ in range(1, k):
            ds = ((x[:, None] - np.array(centers)) ** 2).sum(2).min(1)
            centers.append(x[rng.choice(len(x), p=ds / ds.sum())])
        centers = np.array(centers)
        for __ in range(100):
            ds = ((x[:, None] - centers) ** 2).sum(2)
            lab = ds.argmin(1)
            if len(np.unique(lab)) < k:
                break
            new = np.array([x[lab == j].mean(0) for j in range(k)])
            if np.allclose(centers, new, rtol=0, atol=1e-10):
                cost = ds.min(1).sum()
                if cost < best_cost:
                    best, best_cost = lab.copy(), cost
                break
            centers = new
    if best is None:
        raise ValueError("K-means 无有效收敛解")
    return best


def silhouette(d, labels):
    groups = np.unique(labels)
    a = np.zeros(len(labels))
    b = np.full(len(labels), np.inf)
    for g in groups:
        mask = labels == g
        ds = d[:, mask].sum(1)
        a[mask] = ds[mask] / max(1, mask.sum() - 1)
        b[~mask] = np.minimum(b[~mask], ds[~mask] / mask.sum())
    val = (b - a) / np.maximum(np.maximum(a, b), 1e-12)
    for g in groups:
        if (labels == g).sum() == 1:
            val[labels == g] = 0.0
    return float(np.mean(val))


def cluster_fit(x):
    scale = z(x)
    dist = distance(scale)
    _, ward = hierarchy(dist, "ward", range(3, 7))
    fits = []
    for k in range(3, 7):
        for method, lab in [("Ward", ward[k]), ("K-means", kmeans(scale, k, SEED + k))]:
            order = sorted(range(k), key=lambda j: (round(x[lab == j].mean(0).sum(), 10), j))
            lab = np.array([order.index(i) for i in lab])
            fits.append(
                dict(
                    k=k,
                    method=method,
                    lab=lab,
                    sil=silhouette(dist, lab),
                    sizes=np.bincount(lab),
                    centers=np.array([x[lab == j].mean(0) for j in range(k)]),
                )
            )
    return fits, max(fits, key=lambda a: (a["sil"], -a["k"]))


def cv_compare(x, y, strata, assignment, binary):
    """Training-only normalization, k/method selection, centroids, and outcome fit."""
    x, y = np.asarray(x), np.asarray(y, float)
    folds = np.empty(len(y), int)
    rng = np.random.default_rng(SEED)
    offset = 0
    for cell in sorted(set(assignment)):
        ix = rng.permutation([i for i, s in enumerate(assignment) if s == cell])
        folds[ix] = (np.arange(len(ix)) + offset) % 5
        offset += len(ix)
    preds = np.full((len(y), 3), np.nan)
    for f in range(5):
        test = folds == f
        train = ~test
        _, fit = cluster_fit(x[train])
        scale = np.where(x[train].std(0) > 0, x[train].std(0), 1)
        test_lab = (((x[test, None] - fit["centers"]) / scale) ** 2).sum(2).argmin(1)
        all_lab = np.empty(len(y), int)
        all_lab[train], all_lab[test] = fit["lab"], test_lab
        score = x.sum(1)
        score = ((score - score[train].mean()) / max(score[train].std(), 1e-10))[:, None]
        dummy = (all_lab[:, None] == np.arange(fit["k"])).astype(float)
        ed = indicators(strata)
        for j, feat in enumerate([score, dummy, np.column_stack((score, dummy))]):
            design = np.column_stack((np.ones(len(y)), ed, feat))
            a, target = design[train], y[train]
            penalty = np.eye(a.shape[1])
            penalty[0, 0] = 0
            if binary:
                beta = np.zeros(a.shape[1])
                for _ in range(50):
                    p = 1 / (1 + np.exp(-np.clip(a @ beta, -30, 30)))
                    delta = np.linalg.solve(
                        a.T @ ((p * (1 - p))[:, None] * a) + penalty,
                        a.T @ (target - p) - penalty @ beta,
                    )
                    beta += delta
                    if np.max(abs(delta)) < 1e-8:
                        break
            else:
                beta = np.linalg.solve(a.T @ a + penalty, a.T @ target)
            preds[test, j] = design[test] @ beta
    return [concord(p, y, strata)[0] for p in preds.T]
