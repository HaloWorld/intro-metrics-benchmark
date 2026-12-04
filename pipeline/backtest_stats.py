"""Small, deterministic research statistics for the Stage 3 backtest."""

from collections import defaultdict
from itertools import combinations
from math import comb

import numpy as np
from scipy.stats import rankdata

SEED = 20261204
DRAWS = 999
RISKS = ("area", "year", "route")


def bh(pvalues):
    """BH over the entire registered pool. Untestable slots count as p=1."""
    ordered = sorted(pvalues, key=lambda k: 1 if pvalues[k] is None else pvalues[k])
    adjusted, bound = {}, 1.0
    for i, k in reversed(list(enumerate(ordered, 1))):
        p = pvalues[k]
        bound = min(bound, (1 if p is None else p) * len(ordered) / i)
        adjusted[k] = None if p is None else bound
    return adjusted


def correlations(a, b):
    """Pearson along the last axis, supporting broadcast and constant rows."""
    a = a - np.mean(a, axis=-1, keepdims=True)
    b = b - np.mean(b, axis=-1, keepdims=True)
    denom = np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1)
    return np.divide(
        np.sum(a * b, axis=-1), denom, where=denom > 0, out=np.full(np.shape(denom), np.nan)
    )


def spearman(x, y):
    return float(correlations(rankdata(x), rankdata(y))) if len(x) >= 2 else np.nan


def auc(x, labels):
    yes = np.asarray(labels) == 1
    p = yes.sum()
    if p == 0 or p == len(yes):
        return None
    return float((rankdata(x)[yes].sum() - p * (p + 1) / 2) / (p * (len(yes) - p)))


def design(rows):
    n = len(rows)
    cols = [np.ones(n)]
    strata = defaultdict(list)
    for i, row in enumerate(rows):
        strata[tuple(row[k] for k in RISKS)].append(i)
    for k in RISKS:
        vals = [r[k] for r in rows]
        for level in sorted(set(vals))[1:]:
            cols.append(np.array([v == level for v in vals], dtype=float))
    size = np.log([r["factors"]["words"] for r in rows])
    cols.append(size - size.mean())
    return np.column_stack(cols), list(strata.values())


def sample_indices(groups, n, draws, *, replacement=False):
    rng = np.random.default_rng(SEED)
    index = np.tile(np.arange(n), (draws, 1))
    for g in groups:
        if len(g) > 1:
            if replacement:
                index[:, g] = rng.choice(g, size=(draws, len(g)))
            else:
                index[:, g] = rng.permuted(index[:, g], axis=1)
    return index


def clean_residual(residual, original):
    # The same fitted value must remain a tie after floating-point projection.
    scale = np.maximum(np.ptp(original, axis=-1, keepdims=True), 1.0)
    return np.round(residual / scale, 12) * scale


def spread(x, y):
    """Top minus bottom quartile in y units; ties share fractional membership."""
    x, y = np.atleast_2d(x), np.atleast_2d(y)
    n = x.shape[-1]
    mass = n / 4

    def tail(scores):
        i = int(np.ceil(mass)) - 1
        cut = np.partition(scores, i, axis=-1)[:, i, None]
        below, ties = scores < cut, scores == cut
        weights = below + ties * (
            (mass - below.sum(axis=-1, keepdims=True)) / ties.sum(axis=-1, keepdims=True)
        )
        return np.sum(weights * y, axis=-1) / mass

    return np.where(np.ptp(x, axis=-1) > 0, tail(-x) - tail(x), np.nan)


def interval(values):
    finite = values[np.isfinite(values)]
    return [*np.quantile(finite, [0.025, 0.975]), len(finite)] if len(finite) >= 2 else None


def bootstrap(x, y, design_matrix, groups, draws):
    idx = sample_indices(groups, len(x), draws, replacement=True)
    z = design_matrix[idx]
    xy = np.stack([x[idx], y[idx]], axis=-1)
    # Refit both exposures in every paper-level stratified resample.
    residual = xy - z @ (np.linalg.pinv(z) @ xy)
    xr = clean_residual(residual[:, :, 0], x[idx])
    yr = clean_residual(residual[:, :, 1], y[idx])
    ic = correlations(rankdata(xr, axis=1), rankdata(yr, axis=1))
    diffs = spread(xr, yr)
    diffs[np.ptp(yr, axis=1) == 0] = np.nan

    return interval(ic), interval(diffs), interval(spread(x[idx], y[idx]))


def doc_test(rows, name, target, kind, draws=DRAWS):
    rows = [
        r for r in rows if r["factors"].get(name) is not None and r["targets"].get(target) is not None
    ]
    n = len(rows)
    result = dict(n=n, raw=None, ic=None, p=None, q=None, q_global=None)
    if n < 3:
        return result
    x = np.array([r["factors"][name] for r in rows], dtype=float)
    y = np.array([r["targets"][target] for r in rows], dtype=float)
    result["nonmodal_n"] = int(n - np.unique(x, return_counts=True)[1].max())
    if result["nonmodal_n"] < 5:
        result["degenerate"] = "fewer_than_5_nonmodal"
    if kind == "binary":
        result["cases"] = int(y.sum())
        result["auc"] = auc(x, y)
    if np.ptp(x) == 0 or np.ptp(y) == 0:
        return result
    result["raw"] = spearman(x, y)
    raw_perms = sample_indices([list(range(n))], n, draws)
    raw_null = correlations(rankdata(x), rankdata(y)[raw_perms])
    result["p_raw"] = (1 + np.sum(np.abs(raw_null) >= abs(result["raw"]) - 1e-12)) / (1 + draws)
    if kind in ("score", "tier"):
        result["spread_raw"] = spread(x, y)[0]
    # Projecting one exceptional value onto log length can turn every modal tie
    # into a different rank. Count the independent support before projection.
    if result["nonmodal_n"] < 5:
        return result
    z, groups = design(rows)
    result["movable"] = sum(len(g) for g in groups if len(g) > 1)
    # Words is the size exposure itself, expressed on the same scale as its control.
    x_fit = np.log(x) if name == "words" else x
    inv = np.linalg.pinv(z)
    xr = clean_residual(x_fit - z @ (inv @ x_fit), x_fit)
    yr = clean_residual(y - z @ (inv @ y), y)
    if n - np.linalg.matrix_rank(z) < 2 or np.ptp(xr) == 0 or np.ptp(yr) == 0:
        if kind == "score":
            index = sample_indices(groups, n, draws, replacement=True)
            result["ci_spread_raw"] = interval(spread(x[index], y[index]))
        return result
    result["ic"] = spearman(xr, yr)
    if kind == "binary":
        result["auc_adj"] = auc(xr, y)
    if kind in ("score", "tier"):
        result["spread_adj"] = spread(xr, yr)[0]
    if kind == "score":
        result["ci_ic"], result["ci_spread_adj"], result["ci_spread_raw"] = bootstrap(
            x_fit, y, z, groups, draws
        )
    if result["movable"] == 0:
        return result
    perms = sample_indices(groups, n, draws)
    # Freedman–Lane: add shuffled target residuals to fitted y and project again.
    # The fitted term is annihilated by this second projection.
    shuffled = yr[perms]
    null_res = clean_residual(shuffled - (shuffled @ inv.T) @ z.T, y)
    null = correlations(rankdata(xr), rankdata(null_res, axis=1))
    finite = null[np.isfinite(null)]
    if len(finite):
        result["p"] = (1 + np.sum(np.abs(finite) >= abs(result["ic"]) - 1e-12)) / (1 + len(finite))
    return result


def miss_chance(n, positives, k):
    return comb(n - positives, k) / comb(n, k) if n - positives >= k else 0.0


def top_hits(scores, labels, k):
    """Expected hit under uniform tie breaking at the Kth score; labels can be a batch."""
    k = min(k, len(scores))
    cut = np.sort(scores)[-k]
    above, tie = scores > cut, scores == cut
    needed, total = k - int(above.sum()), int(tie.sum())
    misses = np.array([miss_chance(total, i, needed) for i in range(total + 1)])
    return np.where(labels[..., above].any(axis=-1), 1.0, 1 - misses[labels[..., tie].sum(axis=-1)])


def locate(row, spans, anchor, null_labels):
    sentences = row["sentences"]
    labels = np.array(
        [
            s["block_id"] == anchor["block_id"]
            and s["char_span"][0] < anchor["char_span"][1]
            and anchor["char_span"][0] < s["char_span"][1]
            for s in sentences
        ]
    )
    if not labels.any():
        raise ValueError(f"{row['doc_id']}: official anchor is outside the scored body")
    if labels.all() or not spans:
        return None
    by_sid = defaultdict(list)
    for span in spans:
        by_sid[span["sid"]].append(span["score"])
    # A sentence without a measurable incoming transition/subject ranks last.
    scores = np.array([max(by_sid[s["sid"]], default=-np.inf) for s in sentences])
    p, n = int(labels.sum()), len(scores)
    if row["doc_id"] not in null_labels:
        # Independent within-paper shuffles, identical across factors and Y1 subsets.
        rng = np.random.default_rng([SEED, *row["doc_id"].encode()])
        null_labels[row["doc_id"]] = rng.permuted(np.tile(labels, (DRAWS, 1)), axis=1)
    masks = np.vstack([labels, null_labels[row["doc_id"]]])
    aucs = (masks @ rankdata(scores) - p * (p + 1) / 2) / (p * (n - p))
    hits = [top_hits(scores, masks, k) for k in (1, 3)]
    chance = [1 - miss_chance(n, p, min(k, n)) for k in (1, 3)]
    return np.column_stack([aucs, *hits]), chance, np.ptp(rankdata(scores)) > 0


def sentence_test(docs):
    if not docs:
        return dict(n=0)
    stats = np.mean([d[0] for d in docs], axis=0)
    observed, null = stats[0], stats[1:]
    chance = np.mean([d[1] for d in docs], axis=0)
    p = (1 + np.sum(null >= observed - 1e-12, axis=0)) / (1 + len(null))
    return dict(
        n=len(docs),
        informative=sum(int(d[2]) for d in docs),
        auc=observed[0],
        hit1=observed[1],
        random1=chance[0],
        lift1=observed[1] / chance[0],
        hit3=observed[2],
        random3=chance[1],
        lift3=observed[2] / chance[1],
        p_auc=p[0],
        p1=p[1],
        p3=p[2],
    )


def style(rows, name):
    dev = [r for r in rows if r["universe"] == "dev"]
    valid = [r for r in rows if r["factors"][name] is not None]
    values = [r["factors"][name] for r in valid]
    exposure = (
        float(correlations(np.asarray(values), np.log([r["factors"]["words"] for r in valid])))
        if valid
        else None
    )
    areas = defaultdict(list)
    routes = defaultdict(list)
    for r in dev:
        v = r["factors"][name]
        if v is not None:
            areas[r["area"]].append(v)
            routes[r["route"]].append(v)
    joined = [x for v in areas.values() for x in v]
    r2 = None
    if joined and np.var(joined) > 0:
        r2 = 1 - sum(len(v) * np.var(v) for v in areas.values()) / (len(joined) * np.var(joined))
    latex, pdf = routes["latex"], routes["pdf_layout"]
    nl, npdf = len(latex), len(pdf)
    delta = smd = None
    if nl and npdf:
        delta = np.mean(latex) - np.mean(pdf)
        if nl + npdf > 2:
            sd = np.sqrt((nl * np.var(latex) + npdf * np.var(pdf)) / (nl + npdf - 2))
            if sd > 0:
                smd = delta / sd
    coverage_gap = nl / sum(r["route"] == "latex" for r in dev) - npdf / sum(
        r["route"] == "pdf_layout" for r in dev
    )
    route_flag = (
        not nl
        or not npdf
        or abs(coverage_gap) >= 0.25
        or (smd is not None and abs(smd) >= 0.8)
        or (smd is None and delta not in (None, 0))
    )
    return dict(
        n=len(valid),
        missing=1 - len(valid) / len(rows),
        length_r=exposure,
        area_r2=r2,
        n_latex=nl,
        n_pdf=npdf,
        route_delta=delta,
        route_smd=smd,
        coverage_gap=coverage_gap,
        route_flag=bool(route_flag),
    )


def redundancy(rows, names):
    matrices = {name: {} for name in names}
    adj = {name: set() for name in names}
    for a, b in combinations(names, 2):
        pairs = [
            (r["factors"][a], r["factors"][b])
            for r in rows
            if r["factors"][a] is not None and r["factors"][b] is not None
        ]
        r = spearman(*zip(*pairs)) if len(pairs) >= 3 else np.nan
        matrices[a][b] = matrices[b][a] = r
        if abs(r) >= 0.7:
            adj[a].add(b)
            adj[b].add(a)
    clusters, seen = [], set()
    for a in names:
        if a in seen or not adj[a]:
            continue
        group, todo = set(), [a]
        while todo:
            b = todo.pop()
            if b not in group:
                group.add(b)
                todo.extend(adj[b] - group)
        seen.update(group)
        clusters.append([name for name in names if name in group])
    for a in names:
        values = {r["factors"][a] for r in rows} - {None}
        matrices[a][a] = 1.0 if len(values) > 1 else None
    return [[matrices[a][b] for b in names] for a in names], clusters
