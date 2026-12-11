"""Paired paper bootstrap for EDA-compatible partial effects."""

from types import SimpleNamespace

import numpy as np

from evaluation.eda_report.sections import adjusted_factor
from evaluation.reliability_audit.statistics import divide, metric
from evaluation.rubric_v2_pilot.analysis import difference

from .protocol import DIMS


def scatter(weights, data, groups, standardize=False):
    """Weighted within-cell crossproducts, optionally standardized within each draw/cell."""
    data = np.asarray(data, float)
    k = data.shape[1]
    out = np.zeros((len(weights), k, k))
    for g in sorted(set(groups)):
        ix = np.asarray(groups) == g
        w, z = weights[:, ix], data[ix]
        n = w.sum(1)
        sums = w @ z
        raw = (w @ (z[:, :, None] * z[:, None, :]).reshape(len(z), -1)).reshape(
            -1, k, k
        )
        within = (
            raw
            - (sums[:, :, None] * sums[:, None, :]) / np.maximum(n, 1)[:, None, None]
        )
        if standardize:
            sd = np.sqrt(
                np.maximum(0, np.diagonal(within, axis1=1, axis2=2))
                / np.maximum(n, 1)[:, None]
            )
            sd = np.where(sd > 1e-10, sd, 1)
            within = within / (sd[:, :, None] * sd[:, None, :])
        out += within
    return out


def residual_covariance(mat, target, controls):
    cov = mat[:, target, :][:, :, target]
    if not len(controls):
        return cov
    xx = mat[:, controls, :][:, :, controls]
    xy = mat[:, controls, :][:, :, target]
    return (
        cov
        - xy.transpose(0, 2, 1) @ np.linalg.pinv(xx, rcond=1e-10, hermitian=True) @ xy
    )


def stable_ratio(num, den):
    return divide(num, np.where(den > 1e-10, den, np.nan))


def result_delta(left, right, domain, missing):
    old = metric(left, domain if missing else None)
    new = metric(right, domain if missing else None)
    return {"V1": old, "V1.5": new, "delta": difference(right, left, new, old)}


def type_effects(panel, total, common):
    pp = [p for p, ok in zip(panel.papers, common) if ok]
    w = panel.w[:, common]
    groups = [f"{p['corpus']}/{p['edition']}/{p['tier']}" for p in pp]

    def indicators(key):
        vals = np.array([p[key] for p in pp])
        return (vals[:, None] == np.unique(vals)[None, 1:]).astype(float)

    carriers, types = indicators("carrier"), indicators("type")
    y = np.column_stack([v[common].mean(1) for v in total])
    data = np.column_stack((carriers, types, y))
    cov = scatter(w, data, groups)
    c = list(range(carriers.shape[1]))
    t = list(range(len(c), len(c) + types.shape[1]))
    targets = [data.shape[1] - 2, data.shape[1] - 1]
    result = {}
    for label, base, control in (
        ("corpus_edition_tier", [], "constant"),
        ("also_carrier", c, "carrier"),
    ):
        reduced = residual_covariance(cov, targets, base).diagonal(axis1=1, axis2=2)
        full = residual_covariance(cov, targets, base + t).diagonal(axis1=1, axis2=2)
        effect = np.clip(stable_ratio(reduced - full, reduced), 0, 1)
        row = result_delta(effect[:, 0], effect[:, 1], (0, 1), not common.all())
        for j, name in enumerate(("V1", "V1.5")):
            if not len(pp) or not np.isfinite(effect[0, j]):
                row[name].update(permutation_p=None, added_df=None)
                continue
            people = [
                SimpleNamespace(
                    **{
                        k: p[k]
                        for k in ("corpus", "edition", "tier", "carrier", "type")
                    },
                    constant="all",
                    score=v,
                )
                for p, v in zip(pp, y[:, j])
            ]
            df, estimate, p = adjusted_factor(
                people, "type", lambda r: r.score, control
            )
            if not np.isclose(estimate, effect[0, j], atol=1e-8):
                raise ValueError("稿型增量方差与 EDA 残差分解不一致")
            row[name].update(
                permutation_p=float(p) if df > 0 else None, added_df=int(df)
            )
        result[label] = row
    return {
        "papers": len(pp),
        "registered": len(panel.papers),
        "permutations": 499,
        "models": result,
    }


def conditional_signal(panel, scores, human, common):
    results = {}
    for outcome in ("accept", "early_human"):
        keep = np.array(
            [
                c
                and p["corpus"] == "screen"
                and (outcome == "accept" or p["id"] in human)
                for p, c in zip(panel.papers, common)
            ]
        )
        ps = [p for p, k in zip(panel.papers, keep) if k]
        registered = sum(p["corpus"] == "screen" for p in panel.papers)
        w = panel.w[:, keep]
        editions = [p["edition"] for p in ps]
        y = np.array(
            [
                float(p["tier"] != "Reject")
                if outcome == "accept"
                else human[p["id"]]["mean"]
                for p in ps
            ]
        )
        arrays = []
        for version in scores:
            x = version[keep, :, 1:].mean(1)
            mat = scatter(
                w, np.column_stack((x, y)), editions, outcome == "early_human"
            )
            if outcome == "early_human":
                overall_y = mat[:, 4, 4]
            else:
                overall_y = w @ (y * y) - (w @ y) ** 2 / np.maximum(w.sum(1), 1)
            estimates = []
            for j in range(4):
                residual = residual_covariance(
                    mat, [j, 4], [i for i in range(4) if i != j]
                )
                varx, vary = residual[:, 0, 0], residual[:, 1, 1]
                usable = (varx > 1e-10) & (vary > 1e-10)
                denom = np.sqrt(np.maximum(0, varx) * np.maximum(0, vary))
                r = np.clip(
                    divide(residual[:, 0, 1], np.where(usable, denom, np.nan)), -1, 1
                )
                gain = stable_ratio(r * r * np.maximum(0, vary), overall_y)
                estimates.append((r, gain))
            arrays.append(estimates)
        rows = {}
        for j, d in enumerate(DIMS):
            rows[d] = {
                k: result_delta(
                    arrays[0][j][i], arrays[1][j][i], domain, len(ps) != registered
                )
                for i, (k, domain) in enumerate(
                    (("partial_r", (-1, 1)), ("incremental_r2", (0, 1)))
                )
            }
        results[outcome] = {
            "registered": registered,
            "papers": len(ps),
            "dimensions": rows,
        }
    return results
