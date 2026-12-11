from itertools import product
from math import comb, log, sqrt

import numpy as np

from publication_review.reader import SYNC, SYNC_LONG

from .protocol import DIMS
from .statistics import (
    D,
    Panel,
    auc,
    bounded,
    coverage,
    cube,
    divide,
    metric,
    rowmean,
    runs,
    vector,
)


def k_study(papers, draws):
    panel = Panel(papers, draws)
    a = cube(papers)
    complete = np.isfinite(a[:, :, 0]).all(1)
    a[~complete] = np.nan
    y = a[:, :, 0]
    v = y.var(axis=1, ddof=1)
    sem = np.sqrt(panel.mean(v))
    sem3 = sem / sqrt(3)
    # Empirical conditional distribution of three iid draw-vectors. Calibrate the
    # three-point population variance to the unbiased within-paper variance (3/2).
    median_scores = np.stack(
        [np.median(a[:, ix, 1:], axis=1).sum(1) for ix in product(range(3), repeat=3)],
        axis=1,
    )
    sem_med = np.sqrt(panel.mean(median_scores.var(1) * 1.5))
    missing = not complete.all()
    out = {"coverage": coverage(papers, runs), "metrics": {}, "auc": {}}
    m = out["metrics"]
    for name, value in (
        ("K1_SEM", sem),
        ("K3_mean_SEM_model", sem3),
        ("K3_median_SEM_model", sem_med),
        ("K3_mean_SEM_reduction_model", sem - sem3),
        ("K3_median_SEM_reduction_model", sem - sem_med),
    ):
        m[name] = metric(
            value,
            (-16, 16)
            if missing and "reduction" in name
            else ((0, 16) if missing else None),
        )
    for c in ("Accept-Reject", "Oral-Poster", "ordinal"):
        individual = [auc(panel, y[:, j], c)[1] for j in range(3)]
        k1 = np.mean(individual, axis=0)
        out["auc"][c] = {
            "K1_average_of_three_AUCs": metric(k1, (0, 1) if missing else None)
        }
        for label, scores in (
            ("K3_total_mean", y.mean(1)),
            ("K3_sum_dimension_medians", np.median(a[:, :, 1:], axis=1).sum(1)),
        ):
            measured, values = auc(panel, scores, c)
            out["auc"][c][label] = measured
            out["auc"][c][label + "_minus_K1"] = metric(
                values - k1, (-1, 1) if missing else None
            )
    required = np.floor((1.959963984540054 * sem / 0.5) ** 2) + 1
    m["K_for_95pct_halfwidth_strictly_below_half"] = metric(
        required, (1, None) if missing else None
    )
    # Per paper, exact multinomial probabilities of a four-dimensional mean crossing
    # the all-dimensions floor. Draw all four scores together to retain covariance.
    # Evaluate K=1..60. Right-censor unresolved bootstrap replicates at 61.
    limit = 60
    projected = np.full(panel.size, limit + 1, dtype=float)
    for k in range(1, limit + 1):
        counts = np.array(
            [(i, j, k - i - j) for i in range(k + 1) for j in range(k - i + 1)]
        )
        weights = np.array(
            [comb(k, int(i)) * comb(k - int(i), int(j)) / (3**k) for i, j, _ in counts]
        )
        prob = np.zeros(len(papers))
        for start in range(0, len(counts), 128):
            c = counts[start : start + 128]
            ok = (np.einsum("nr,prv->pnv", c, a[:, :, 1:]) >= 2 * k).all(2)
            prob += ok @ weights[start : start + len(c)]
        flip = panel.mean(np.where(complete, 2 * prob * (1 - prob), np.nan))
        projected[(projected == limit + 1) & (flip < 0.05)] = k
        if k in (1, 2, 3, 5, 10, 20, 40, 60):
            m[f"modeled_floor_flip/K{k}"] = metric(flip, (0, 1) if missing else None)
    if not complete.any():
        projected[:] = np.nan
    m["K_for_floor_flip_below_5pct_censored_at_61"] = metric(
        projected, (1, None) if missing else None
    )
    out["right_censor_code"] = 61
    # Costs use real Batch token usage. Hypothetical Sync reprices those same
    # tokens, without pretending a synchronous experiment was run.
    for route in ("Batch", "Sync_equivalent"):
        vals = []
        for p in papers:
            costs = []
            for s in runs(p):
                bill = p["scores"].get(s, {}).get("billing", {})
                usage = bill.get("usage")
                if usage:
                    cost = (
                        float(bill["usd"])
                        if route == "Batch"
                        else float(
                            (
                                SYNC_LONG if usage["input_tokens"] > 272000 else SYNC
                            ).cost(usage)
                        )
                    )
                    costs.append(cost)
            vals.append(np.mean(costs) if len(costs) == 3 else np.nan)
        base = panel.mean(vals)
        m[route + "/one_run_usd"] = metric(
            base, (0, None) if not np.isfinite(vals).all() else None
        )
        m[route + "/K3_usd"] = metric(
            3 * base, (0, None) if not np.isfinite(vals).all() else None
        )
        m[route + "/halfwidth_target_usd"] = metric(
            required * base, (0, None) if missing else None
        )
        cost = np.where(projected <= limit, projected * base, np.nan)
        m[route + "/floor_target_usd_if_identified"] = metric(
            cost, (0, None) if missing or np.any(projected > limit) else None
        )
    return out


def evidence_study(papers, draws, claim_votes):
    panel = Panel(papers, draws)
    sets = ["all", "equal_evidence", "different_evidence"]
    out = {}
    equal = []
    agreement = []
    literal = []
    similar = {d: [] for d in DIMS}
    exact = {d: [] for d in DIMS}
    for p in papers:
        a, b = [p["scores"].get(s, {}) for s in ("r1", "r2")]
        if a.get("status") != "valid" or b.get("status") != "valid":
            equal.append(None)
            agreement.append(np.nan)
            literal.append(np.nan)
            for d in DIMS:
                similar[d].append(np.nan)
                exact[d].append(np.nan)
            continue
        x, y = a["pack"], b["pack"]
        equal.append(x == y)
        same = x["main_claim_zh"] == y["main_claim_zh"]
        literal.append(float(same))
        adjudicated = claim_votes.get(p["id"])
        agreement.append(
            1.0 if same else (float(adjudicated) if adjudicated is not None else np.nan)
        )
        for d in DIMS:
            u, v = x["excerpt_ids"][d], y["excerpt_ids"][d]
            exact[d].append(float(u == v))
            similar[d].append(len(set(u) & set(v)) / len(set(u) | set(v)))
    out["selection"] = {
        "coverage": coverage(papers, lambda p: ("r1", "r2")),
        "N_semantic_adjudicated": int(np.isfinite(agreement).sum()),
        "metrics": {
            "claim_exact_text": bounded(panel, literal, 0, 1),
            "claim_same_meaning": bounded(panel, agreement, 0, 1),
        },
    }
    for d in DIMS:
        out["selection"]["metrics"][d + "/ids_exact_order"] = bounded(
            panel, exact[d], 0, 1
        )
        out["selection"]["metrics"][d + "/Jaccard"] = bounded(panel, similar[d], 0, 1)
    for name in sets:
        pp = [
            p
            for p, eq in zip(papers, equal)
            if name == "all" or eq == (name == "equal_evidence")
        ]
        sub = Panel(pp, draws)
        m = {}
        judge_slots = ("e1_j1", "e1_j2", "e2_j1", "e2_j2")
        row = {
            "coverage": coverage(pp, lambda p, slots=judge_slots: slots),
            "N_unknown_selection": equal.count(None),
            "metrics": m,
        }
        # Each paper receives total weight one; one available pack still informs within-pack noise.
        for k, d in enumerate(D):
            mx = 16 if k == 0 else 4
            j = np.array([[vector(p, s)[k] for s in judge_slots] for p in pp]).reshape(
                -1, 4
            )
            orig = np.array(
                [[vector(p, s)[k] for s in ("r1", "r2")] for p in pp]
            ).reshape(-1, 2)
            dif = j[:, [0, 2]] - j[:, [1, 3]]
            within = rowmean(dif**2 / 2)
            v = bounded(sub, within, 0, mx**2 / 2, np.sqrt)
            if np.isnan(dif).any():
                v["missing_bounds"] = [0, mx / sqrt(2)]
            m[d + "/same_pack_SEM"] = v
            m[d + "/same_pack_jump_ge_.5"] = bounded(
                sub, rowmean(np.where(np.isfinite(dif), abs(dif) >= 0.5, np.nan)), 0, 1
            )
            if np.isnan(dif).any():
                m[d + "/same_pack_jump_ge_.5"]["missing_bounds"] = [0, 1]
            diff = j[:, 2:].mean(1) - j[:, :2].mean(1)
            m[d + "/E2_mean_minus_E1_mean"] = bounded(sub, diff, -mx, mx)
            m[d + "/abs_E2_mean_minus_E1_mean"] = bounded(sub, abs(diff), 0, mx)
            msw = sub.mean(np.where(np.isfinite(diff), within, np.nan))
            ms_e = sub.mean(diff**2)
            between = np.maximum(0, (ms_e - msw) / 2)
            m[d + "/between_selection_variance"] = metric(
                between, (0, mx**2) if np.isnan(diff).any() else None
            )
            m[d + "/between_selection_variance_fraction"] = metric(
                divide(between, between + msw), (0, 1) if np.isnan(diff).any() else None
            )
            m[d + "/judge_minus_original"] = bounded(
                sub, j.mean(1) - orig.mean(1), -mx, mx
            )
        l1 = []
        for p in pp:
            v = np.array([vector(p, s)[1:] for s in judge_slots])
            dif = np.abs(v[[0, 2]] - v[[1, 3]]).sum(1)
            l1.append(np.nanmean(dif) if np.isfinite(dif).any() else np.nan)
        m["same_pack_L1_mean"] = bounded(sub, l1, 0, 16)
        if any(any(not np.isfinite(vector(p, s)[0]) for s in judge_slots) for p in pp):
            m["same_pack_L1_mean"]["missing_bounds"] = [0, 16]
        row["N_valid_within"] = sum(
            any(
                all(np.isfinite(vector(p, s)[0]) for s in slots)
                for slots in (judge_slots[:2], judge_slots[2:])
            )
            for p in pp
        )
        out[name] = row
    return out


def dimension_diagnostics(papers, draws):
    panel = Panel(papers, draws)
    out = {}
    n = len(runs(papers[0]))
    a = cube(papers)[:, :n]
    for k, d in enumerate(DIMS, 1):
        v = a[:, :, k]
        m = {}
        masses = []
        partial = not np.isfinite(v).all()
        for grade in np.arange(0, 4.5, 0.5):
            per = rowmean(np.where(np.isfinite(v), v == grade, np.nan))
            val = panel.mean(per)
            masses.append(val)
            m[f"level/{grade:g}"] = metric(val, (0, 1) if partial else None)
        masses = np.array(masses)
        m["largest_bin_share"] = metric(masses.max(0), (0, 1) if partial else None)
        entropy = -(masses * np.log(np.where(masses > 0, masses, 1))).sum(0) / log(9)
        m["normalized_entropy"] = metric(entropy, (0, 1) if partial else None)
        m["below_2"] = metric(
            panel.mean(rowmean(np.where(np.isfinite(v), v < 2, np.nan))),
            (0, 1) if partial else None,
        )
        pairs = [
            np.where(
                np.isfinite(v[:, j] - v[:, i]), abs(v[:, j] - v[:, i]) >= 0.5, np.nan
            )
            for i in range(n)
            for j in range(i + 1, n)
        ]
        m["jump_ge_.5"] = metric(
            panel.mean(rowmean(np.array(pairs).T)), (0, 1) if partial else None
        )
        signals = []
        for c in (
            ("Accept-Reject", "Oral-Poster")
            if papers[0]["corpus"] == "screen"
            else ("ordinal",)
        ):
            vals = [auc(panel, v[:, j], c)[1] for j in range(n)]
            m["AUC/" + c] = metric(np.mean(vals, axis=0), (0, 1) if partial else None)
            low = m["AUC/" + c]["ci95"][0]
            if low is not None and low > 0.5:
                signals.append(c)
        tier_rates = {}
        for tier in sorted({p["tier"] for p in papers}):
            selected = [i for i, p in enumerate(papers) if p["tier"] == tier]
            group = [papers[i] for i in selected]
            vals = v[selected]
            res = bounded(
                Panel(group, draws),
                rowmean(np.where(np.isfinite(vals), vals < 2, np.nan)),
                0,
                1,
            )
            if np.isnan(vals).any():
                res["missing_bounds"] = [0, 1]
            tier_rates[tier] = {"coverage": coverage(group, runs, 1), "metric": res}
        modal = m["largest_bin_share"]["estimate"]
        jump = m["jump_ge_.5"]["estimate"]
        out[d] = {
            "coverage": coverage(papers, runs, 1),
            "metrics": m,
            "below_2_by_tier": tier_rates,
            "signals_with_lower_CI_above_half": signals,
            "high_noise": None if jump is None else jump >= 0.40,
            "near_constant": None if modal is None else modal >= 0.80,
        }
    return out
