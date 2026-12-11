"""Paper-weighted ranks, within-edition comparisons and paper-cluster intervals."""
from collections import Counter, defaultdict
from itertools import combinations, permutations
from math import comb, sqrt
from statistics import mean
from zlib import crc32

import numpy as np

REPS = 1999
SEED = 20261211


def describe(values):
    a = np.asarray(values, dtype=float)
    if not len(a):
        return {"n": 0}
    q = np.quantile(a, [0, .1, .25, .5, .75, .9, 1]).tolist()
    return dict(n=len(a), mean=float(a.mean()), sd=float(a.std()),
                **dict(zip(("min", "p10", "p25", "median", "p75", "p90", "max"), q)))


def proportion(k, n):
    if not n:
        return {"count": k, "denominator": n, "fraction": None, "wilson95": None}
    p = k / n
    z = 1.959963984540054
    center = (p + z*z/(2*n)) / (1 + z*z/n)
    half = z * sqrt(p*(1-p)/n + z*z/(4*n*n)) / (1 + z*z/n)
    return {"count": k, "denominator": n, "fraction": p,
            "wilson95": [max(0., center-half), min(1., center+half)]}


def score_distribution(values):
    counts = Counter(values)
    return describe(values) | {
        "histogram": {str(k): proportion(v, len(values)) for k, v in sorted(counts.items())},
        "distinct": len(counts),
        "modal_share": max(counts.values()) / len(values) if counts else None,
    }


def human_pairs(grades):
    # Both orientations. A paper with seven reviews has the same mass as one with two.
    return list(permutations(grades, 2))


def half_pairs(grades):
    pairs = []
    n = len(grades)
    for selected in combinations(range(n), n // 2):
        a = mean(grades[i] for i in selected)
        b = mean(grades[i] for i in range(n) if i not in selected)
        pairs.append((a, b))
        if n % 2:
            pairs.append((b, a))
    return pairs


def bootstrap(tiers, seed=SEED, reps=REPS):
    rng = np.random.default_rng(seed)
    w = np.ones((reps + 1, len(tiers)), dtype=float)
    for key in sorted(set(tiers)):
        ix = np.flatnonzero(np.array(tiers) == key)
        w[1:, ix] = rng.multinomial(len(ix), np.full(len(ix), 1/len(ix)), size=reps)
    return w


def _marginal(joint, coordinates):
    levels, code = np.unique(coordinates, return_inverse=True)
    order = np.argsort(code, kind="stable")
    start = np.searchsorted(code[order], np.arange(len(levels)))
    counts = np.add.reduceat(joint[:, order], start, axis=1)
    return (counts.cumsum(axis=1) - counts / 2)[:, code]


def rank_correlation(observations, weights):
    """Exact empirical midrank correlation under random uniform within-paper draws."""
    support = sorted({xy for per_paper in observations for xy in per_paper})
    pos = {z: j for j, z in enumerate(support)}
    empirical = np.zeros((len(observations), len(support)))
    for i, pairs in enumerate(observations):
        for key, count in Counter(pairs).items():
            empirical[i, pos[key]] = count / len(pairs)
    # Chunk so full-inventory replays fit on a laptop.
    output = []
    coords = np.asarray(support)
    for start in range(0, len(weights), 128):
        mass = weights[start:start+128] @ empirical
        midpoint = mass.sum(axis=1, keepdims=True) / 2
        a = _marginal(mass, coords[:, 0]) - midpoint
        b = _marginal(mass, coords[:, 1]) - midpoint
        cov = (mass*a*b).sum(axis=1)
        var = np.sqrt((mass*a*a).sum(axis=1) * (mass*b*b).sum(axis=1))
        output.append(np.divide(cov, var, out=np.full(len(var), np.nan), where=var > 1e-12))
    return np.concatenate(output)


def auc(scores, accepted, weights):
    labels = np.asarray(accepted, dtype=bool)
    pairs = int(labels.sum() * (~labels).sum())
    if not pairs:
        return np.full(len(weights), np.nan), 0
    _, code = np.unique(scores, return_inverse=True)
    indicator = np.eye(max(code)+1)[code]
    pos = weights[:, labels] @ indicator[labels]
    neg = weights[:, ~labels] @ indicator[~labels]
    # The strata preserve the number of accepted and rejected papers.
    return (pos*(neg.cumsum(axis=1)-neg/2)).sum(axis=1) / pairs, pairs


def estimate(values):
    v = float(values[0])
    good = values[1:][np.isfinite(values[1:])]
    return {"value": v if np.isfinite(v) else None,
            "ci95": np.quantile(good, [.025, .975]).tolist() if np.isfinite(v) and len(good) else None,
            "bootstrap_valid": len(good)}


def combine(series):
    if not series:
        return np.full(REPS+1, np.nan)
    arrays = np.array([a for a, _ in series])
    denominators = np.array([n for _, n in series])[:, None]
    num = np.nansum(arrays * denominators, axis=0)
    den = (np.isfinite(arrays) * denominators).sum(axis=0)
    return np.divide(num, den, out=np.full(len(num), np.nan), where=den > 0)


def by_edition(papers):
    grouped = defaultdict(list)
    for r in sorted(papers, key=lambda p: p["blind_id"]):
        grouped[r["edition"]].append(r)
    return dict(sorted(grouped.items()))


def human_baseline(papers):
    editions = {}
    combined = defaultdict(list)
    totals = Counter()
    for ed, group in by_edition(papers).items():
        usable = [p for p in group if p["complete"] and p["ratings"]]
        pairable = [p for p in usable if len(p["ratings"]) >= 2]
        counts = dict(n=len(group), n_mean=len(usable), n_pair=len(pairable),
                      unordered_reviewer_pairs=sum(comb(len(p["ratings"]), 2) for p in pairable))
        stats = {}
        if usable:
            weights = bootstrap([r["tier"] for r in usable], SEED + crc32(ed.encode()))
            av, pairs = auc([mean(p["ratings"]) for p in usable],
                            [p["tier"] != "Reject" for p in usable], weights)
            stats["mean_auc"] = estimate(av)
            combined["mean_auc"].append((av, pairs))
        else:
            pairs = 0
        counts["decision_pairs"] = pairs
        for key, method in (("pair_rho", human_pairs), ("split_half_rho", half_pairs)):
            rv = np.full(REPS+1, np.nan)
            if len(pairable) >= 3:
                weights = bootstrap([r["tier"] for r in pairable], SEED + crc32(ed.encode()))
                rv = rank_correlation([method(p["ratings"]) for p in pairable], weights)
            stats[key] = estimate(rv)
            combined[key].append((rv, len(pairable)))
        if len(pairable) >= 3:
            n_pairs = [comb(len(p["ratings"]),2) for p in pairable]
            rv = rank_correlation([human_pairs(p["ratings"]) for p in pairable], weights * n_pairs)
            stats["equal_reviewer_pair_rho"] = estimate(rv)
            combined["equal_reviewer_pair_rho"].append((rv,sum(n_pairs)))
        editions[ed] = counts | stats
        totals.update(counts)
    return {"editions": editions, "pooled_within_edition": dict(totals) |
            {k: estimate(combine(v)) for k, v in combined.items()}}


def model_metrics(papers, arms, reference=None):
    """All requested arms on exactly the same papers and bootstrap weights."""
    editions = {}
    combined = {a: defaultdict(list) for a in arms}
    metrics = ("rho_mean", "rho_one_reviewer", "auc")
    total_pairs = 0
    for ed, group in by_edition(papers).items():
        weights = bootstrap([r["tier"] for r in group], SEED + crc32(ed.encode()))
        grades = [r["ratings"] for r in group]
        accepted = [r["tier"] != "Reject" for r in group]
        pairs = sum(accepted) * (len(group) - sum(accepted))
        total_pairs += pairs
        line = editions[ed] = dict(n=len(group), accept=sum(accepted), reject=len(group)-sum(accepted),
                                    decision_pairs=pairs, arms={})
        arrays = {}
        for arm in arms:
            s = [r["scores"][arm] for r in group]
            null = np.full(REPS+1, np.nan)
            arrays[arm] = {
                "rho_mean": rank_correlation([[(x, mean(g))] for x,g in zip(s, grades)], weights) if len(s) >= 3 else null,
                "rho_one_reviewer": rank_correlation([[(x,y) for y in g] for x,g in zip(s, grades)], weights) if len(s) >= 3 else null,
                "auc": auc(s, accepted, weights)[0],
            }
            line["arms"][arm] = {k: estimate(v) for k, v in arrays[arm].items()}
            for k, v in arrays[arm].items():
                combined[arm][k].append((v, pairs if k == "auc" else len(group)))
        if reference:
            line["delta_vs_v1"] = {a: {k: estimate(arrays[a][k]-arrays[reference][k]) for k in metrics}
                                   for a in arms if a != reference}
    merged = {a: {k: combine(combined[a][k]) for k in metrics} for a in arms}
    pooled = dict(n=len(papers), decision_pairs=total_pairs,
                  arms={a: {k: estimate(v) for k, v in arm.items()} for a, arm in merged.items()})
    if reference:
        pooled["delta_vs_v1"] = {a: {k: estimate(v-merged[reference][k]) for k, v in arm.items()}
                                 for a, arm in merged.items() if a != reference}
    return {"editions": editions, "pooled_within_edition": pooled}
