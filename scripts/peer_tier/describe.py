"""Describe scores in their own units and their same-edition association with reviewers."""
from collections import Counter
import json
from statistics import fmean

import numpy as np
from scipy.stats import rankdata

from score import BLIND_PHASES, OUT, ci, load_rows, named_rng


def distribution(values):
    a = np.asarray(values, dtype=float)
    if not len(a):
        return {"n": 0}
    return {
        "n": len(a), "mean": float(a.mean()), "sd": float(a.std(ddof=1)) if len(a) > 1 else None,
        "quantiles": np.quantile(a, [0, .25, .5, .75, 1]).tolist(),
        "histogram": sorted(Counter(float(x) for x in values).items()),
    }


def rho(x, y):
    a = rankdata(x, axis=-1)
    b = rankdata(y, axis=-1)
    a -= a.mean(axis=-1, keepdims=True)
    b -= b.mean(axis=-1, keepdims=True)
    denom = np.sqrt((a*a).sum(axis=-1) * (b*b).sum(axis=-1))
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a*b).sum(axis=-1) / denom


def summarize(rows, scores, name):
    pairs = {}
    dist = {}
    for grade in sorted({r["grade"] for r in rows}):
        group = [r for r in rows if r["grade"] == grade and r["id"] in scores]
        dist[grade] = distribution([scores[r["id"]] for r in group])
    for kind in ("early", "final"):
        common = [r for r in rows if r["id"] in scores and r.get(kind)]
        if len(common) < 3:
            pairs[kind] = {"n": len(common)}
            continue
        x = np.array([scores[r["id"]] for r in common])
        y = np.array([fmean(r[kind]) for r in common])
        indices = [np.array([i for i, r in enumerate(common) if r["grade"] == g])
                   for g in sorted({r["grade"] for r in common})]
        rng = named_rng("rank association " + name + kind)
        boots = []
        for batch in [100] * 39 + [99]:
            idx = np.concatenate([rng.choice(ix, size=(batch, len(ix))) for ix in indices], axis=1)
            boots.extend(rho(x[idx], y[idx]))
        good = np.asarray(boots)
        good = good[np.isfinite(good)]
        point = rho(x, y)
        pairs[kind] = {"n": len(common), "rho": float(point) if np.isfinite(point) else None,
                       "ci": ci(good) if len(good) else None, "valid_draws": len(good)}
    return {"grades": dist, "vs_reviewer": pairs}


def main():
    rows = [r for r in load_rows() if r["status"] == "included"]
    results = {}
    for edition in sorted({r["edition"] for r in rows}):
        group = [r for r in rows if r["edition"] == edition]
        columns = {}
        if "intro" in group[0]:
            scores = {r["id"]: r["intro"] for r in group}
            columns["historical_intro"] = summarize(group, scores, edition)
        columns["early_reviewer"] = {
            str(g): distribution([fmean(r["early"]) for r in group if r["grade"] == g and r["early"]])
            for g in sorted({r["grade"] for r in group})
        }
        results[edition] = columns
    for phase in BLIND_PHASES:
        path = OUT / (phase + "_readings.json")
        if path.is_file():
            fresh = json.loads(path.read_text())["rows"]
            group = [r for r in rows if r["edition"] == "ICLR 2026"]
            results[phase] = {m: summarize(
                group, {r["id"]: r[m] for r in fresh if r["valid"]}, phase + m
            ) for m in ("peer_score", "rubric")}
    (OUT / "distributions.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
