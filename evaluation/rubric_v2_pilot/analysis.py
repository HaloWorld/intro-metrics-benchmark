"""All resampling units are registered papers. Both versions use the same draws."""

from collections import Counter, defaultdict
from decimal import Decimal

import numpy as np

from evaluation.reliability_audit.cohorts import read
from evaluation.reliability_audit.statistics import divide, metric, rowmean
from publication_review.reader import SYNC, SYNC_LONG
from publication_review.storage import digest, dump, write_bytes

from .checklist import DIMENSIONS, HERE, ITEMS
from .materials import SEED, WORK, stratum

B = 10_000
LABELS = ("total", *DIMENSIONS)
RULES = ("all_8", "at_least_7_and_support")
STATES = ("valid", "recognized", "unusable", "citation_or_schema_fail", "api_error")


class Panel:
    def __init__(self, papers, draws=B, weights=None):
        self.papers = papers
        if weights is None:
            weights = np.ones((draws + 1, len(papers)), dtype=float)
            strata = defaultdict(list)
            for i, p in enumerate(papers):
                strata[stratum(p)].append(i)
            rng = np.random.default_rng(SEED)
            for _, ix in sorted(strata.items()):
                weights[1:, ix] = rng.multinomial(
                    len(ix), np.full(len(ix), 1 / len(ix)), size=draws
                )
        self.w = weights

    def sub(self, mask):
        return Panel(
            [p for p, ok in zip(self.papers, mask) if ok], weights=self.w[:, mask]
        )

    def mean(self, values):
        values = np.asarray(values, dtype=float)
        return divide(
            self.w @ np.nan_to_num(values, nan=0.0),
            self.w @ np.isfinite(values).astype(float),
        )


def bounded(panel, values, lo, hi, transform=lambda v: v):
    values = np.asarray(values, dtype=float)
    lower = transform(np.where(np.isfinite(values), values, lo).mean())
    upper = transform(np.where(np.isfinite(values), values, hi).mean())
    return metric(transform(panel.mean(values)), (lower, upper))


def repeated_mean(panel, values, lo=0, hi=1):
    known = np.isfinite(values)
    lower = np.where(known, values, lo).mean()
    upper = (
        None
        if hi is None and not known.all()
        else np.where(known, values, hi or 0).mean()
    )
    return metric(panel.mean(rowmean(values)), (lower, upper))


def difference(left, right, measured, reference):
    a, b = measured["missing_bounds"], reference["missing_bounds"]
    lo = a[0] - b[1] if a[0] is not None and b[1] is not None else None
    hi = a[1] - b[0] if a[1] is not None and b[0] is not None else None
    return metric(left - right, (lo, hi))


class Comparisons:
    def __init__(self, panel, corpus):
        tiers = ("outside", "C", "B", "A")

        def above(p, q):
            if corpus == "screen":
                return (
                    p["edition"] == q["edition"]
                    and p["tier"] != "Reject"
                    and q["tier"] == "Reject"
                )
            return tiers.index(p["tier"]) > tiers.index(q["tier"])

        pairs = [
            (i, j)
            for i, p in enumerate(panel.papers)
            for j, q in enumerate(panel.papers)
            if above(p, q)
        ]
        self.high, self.low = np.asarray(pairs, dtype=int).reshape(-1, 2).T
        self.w = panel.w[:, self.high] * panel.w[:, self.low]
        self.n = len(pairs)

    def auc(self, y):
        high, low = y[self.high], y[self.low]
        known = np.isfinite(high) & np.isfinite(low)
        ties = (high == low).astype(float)
        out, arrays = {}, {}
        for k, value in (("auc", (high > low) + 0.5 * ties), ("ties", ties)):
            values = divide(
                self.w @ np.where(known, value, 0.0), self.w @ known.astype(float)
            )
            numerator = value[known].sum()
            limits = (
                (numerator / self.n, (numerator + self.n - known.sum()) / self.n)
                if self.n
                else (None, None)
            )
            out[k] = metric(values, limits)
            arrays[k] = values
        out.update(registered_pairs=self.n, valid_pairs=int(known.sum()))
        return out, arrays

    def rounds(self, values):
        one, a = self.auc(values[:, 0])
        two, b = self.auc(values[:, 1])
        avg, arrays = {}, {}
        for k in ("auc", "ties"):
            arrays[k] = (a[k] + b[k]) / 2
            limits = [
                np.mean(pair) if None not in pair else None
                for pair in zip(one[k]["missing_bounds"], two[k]["missing_bounds"])
            ]
            avg[k] = metric(arrays[k], limits)
        return {"r1": one, "r2": two, "mean": avg}, {"r1": a, "r2": b, "mean": arrays}


def distribution(panel, values, maximum, step):
    levels = np.arange(0, maximum + step, step)
    valid = np.isfinite(values)
    partial = not valid.all()
    masses = np.stack(
        [panel.mean(rowmean(np.where(valid, values == x, np.nan))) for x in levels],
        axis=1,
    )
    cum = np.cumsum(masses, axis=1)
    mu = masses @ levels
    sd = np.sqrt(np.maximum(0, masses @ (levels**2) - mu**2))

    def quantile(q):
        return np.where(
            np.isfinite(mu), levels[np.argmax(cum >= q - 1e-12, axis=1)], np.nan
        )

    entropy = -(masses * np.log(np.where(masses > 0, masses, 1))).sum(1)

    def summary(v, domain):
        return metric(v, domain if partial else None)

    highest = np.max(masses, axis=1)
    return {
        "mean": repeated_mean(panel, values, 0, maximum),
        "sd": summary(sd, (0, maximum / 2)),
        "iqr": summary(quantile(0.75) - quantile(0.25), (0, maximum)),
        "normalized_entropy": summary(entropy / np.log(len(levels)), (0, 1)),
        "entropy_common_half_grid": summary(entropy / np.log(2 * maximum + 1), (0, 1)),
        "largest_bin_share": summary(highest, (1 / len(levels), 1)),
        "modal_levels": [
            float(x) for x, v in zip(levels, masses[0]) if np.isclose(v, highest[0])
        ],
        "histogram": {
            f"{x:g}": repeated_mean(panel, np.where(valid, values == x, np.nan))
            for x in levels
        },
    }


def stability(panel, scores, floors):
    results, draws = {}, {}
    for j, name in enumerate(LABELS):
        vals = scores[:, :, j]
        dx = vals[:, 1] - vals[:, 0]
        maxscore = 16 if name == "total" else 4
        results[name + "/SEM"] = bounded(panel, dx**2 / 2, 0, maxscore**2 / 2, np.sqrt)
        if j:
            continue
        results["total/MPAD"] = bounded(panel, abs(dx), 0, 16)
        mask = np.isfinite(dx)
        count = panel.w @ mask.astype(float)
        averages = np.where(mask, vals.mean(1), np.nan)
        within = panel.mean(dx**2 / 2)
        variance = np.maximum(0, panel.mean(averages**2) - panel.mean(averages) ** 2)
        msb = divide(2 * variance * count, count - 1)
        msb = np.where(count >= 2, msb, np.nan)
        sd_between = np.sqrt(np.maximum(0, (msb - within) / 2))
        for k, v, bounds in (
            ("ICC", divide(msb - within, msb + within), (-1, 1)),
            ("SD_between", sd_between, (0, 16)),
            ("SEM/SD_between", divide(np.sqrt(within), sd_between), (0, None)),
        ):
            results[k] = metric(v, bounds if not mask.all() else None)
            draws[k] = v
    delta = scores[:, 1] - scores[:, 0]
    ok = np.isfinite(delta[:, 0])
    l1 = np.abs(delta[:, 1:]).sum(1)
    results["L1_mean"] = bounded(panel, l1, 0, 16)
    results["L1_distribution"] = {
        f"{v:g}": bounded(panel, np.where(ok, l1 == v, np.nan), 0, 1)
        for v in np.arange(0, 16.5, 0.5)
    }
    canceled = np.where(ok, (delta[:, 0] == 0) & (l1 > 0), np.nan)
    results["cancellation"] = bounded(panel, canceled, 0, 1)
    results["cancellation_given_total_equal"] = metric(
        divide(
            panel.mean(canceled), panel.mean(np.where(ok, delta[:, 0] == 0, np.nan))
        ),
        (0, 1) if not ok.all() else None,
    )
    for name, f in floors.items():
        flip = np.where(ok, f[:, 0] != f[:, 1], np.nan)
        results[name] = bounded(panel, flip, 0, 1)
        draws[name] = panel.mean(flip)
    return results, draws


def grouped_gap(panel, values, high):
    hi, lo = panel.sub(high), panel.sub(~high)
    a, b = repeated_mean(hi, values[high]), repeated_mean(lo, values[~high])
    return difference(
        hi.mean(rowmean(values[high])), lo.mean(rowmean(values[~high])), a, b
    )


def item_table(panel, panels, indices, comparisons, cells):
    out = {}
    for name in ITEMS:
        values = np.array(
            [
                [r["items"][name] if r["status"] == "valid" else np.nan for r in pair]
                for pair in cells
            ]
        )
        both = np.isfinite(values).all(1)
        rate = repeated_mean(panel, values)
        flip = bounded(
            panel, np.where(both, values[:, 0] != values[:, 1], np.nan), 0, 1
        )
        row = {
            "pass": rate,
            "flip": flip,
            "papers_any": int(np.isfinite(values).any(1).sum()),
            "papers_both": int(both.sum()),
            "flags": [],
        }
        for corpus, pp in panels.items():
            val = values[indices[corpus]]
            high = np.array(
                [
                    p["tier"] != "Reject"
                    if corpus == "screen"
                    else p["tier"] in ("A", "B")
                    for p in pp.papers
                ]
            )
            row[corpus + "_gap"] = grouped_gap(pp, val, high)
            if corpus == "screen":
                row["screen_auc"] = comparisons[corpus].rounds(val)[0]
        for flag, value, pred in (
            ("过松", rate, lambda x: x > 0.9),
            ("过死", rate, lambda x: x < 0.1),
            ("高波动", flip, lambda x: x > 0.2),
        ):
            if value["estimate"] is not None and pred(value["estimate"]):
                row["flags"].append(flag)
        out[name] = row
    return out


def missingness(panel, cells):
    ok = np.array([[r["status"] == "valid" for r in pair] for pair in cells])
    counts = Counter(r["status"] for pair in cells for r in pair)
    paper_counts = {
        k: sum(any(r["status"] == k for r in pair) for pair in cells) for k in STATES
    }
    flags = np.array(
        [[r.get("redaction", False) for r in pair] for pair in cells], dtype=bool
    )
    costs = {k: np.full(ok.shape, np.nan) for k in ("batch", "sync_equivalent")}
    for i, pair in enumerate(cells):
        for j, r in enumerate(pair):
            b = r["billing"]
            if b.get("usd") is not None:
                costs["batch"][i, j] = float(b["usd"])
            if b.get("usage") is not None:
                usage = b["usage"]
                rate = SYNC_LONG if usage["input_tokens"] > 272000 else SYNC
                costs["sync_equivalent"][i, j] = float(rate.cost(usage))
    out = {
        "registered_papers": len(cells),
        "registered_slots": 2 * len(cells),
        "papers_both_valid": int(ok.all(1).sum()),
        "papers_any_valid": int(ok.any(1).sum()),
        "status_slots": {k: counts[k] for k in STATES},
        "status_papers": paper_counts,
        "redaction_slots": int(flags.sum()),
        "redaction_papers": int(flags.any(1).sum()),
        "valid_rate": repeated_mean(panel, ok),
        "missing_rate": repeated_mean(panel, ~ok),
        "both_valid_rate": bounded(panel, ok.all(1), 0, 1),
        "known_batch_usd": str(
            sum(
                (
                    Decimal(r["billing"]["usd"])
                    for pair in cells
                    for r in pair
                    if r["billing"].get("usd") is not None
                ),
                Decimal(0),
            )
        ),
        "unknown_bills": int(np.isnan(costs["batch"]).sum()),
    }
    for route, vals in costs.items():
        out[route + "_one_run_usd"] = repeated_mean(panel, vals, 0, None)
        sums = vals.sum(1)
        out[route + "_two_runs_usd"] = metric(
            panel.mean(sums), (0, None) if np.isnan(sums).any() else None
        )
    return out, panel.mean((~ok).mean(1))


def pool_arrays(cells, common, version):
    score = np.array(
        [
            [
                [r["total"], *r["dims"]] if r["status"] == "valid" else [np.nan] * 5
                for r in pair
            ]
            for pair in cells
        ],
        dtype=float,
    )
    score[~common] = np.nan
    if version == "V1":
        f = np.where(np.isfinite(score[:, :, 0]), (score[:, :, 1:] >= 2).all(2), np.nan)
        return score, {"four_ge_2": f}, {}
    parts = {
        k: np.array(
            [
                [r[k] if r["status"] == "valid" else np.nan for r in pair]
                for pair in cells
            ],
            dtype=float,
        )
        for k in ("floor_score", "strength_score")
    }
    floors = {
        k: np.array(
            [
                [r["floor_pass"][k] if r["status"] == "valid" else np.nan for r in pair]
                for pair in cells
            ],
            dtype=float,
        )
        for k in RULES
    }
    for a in (*parts.values(), *floors.values()):
        a[~common] = np.nan
    return score, floors, parts


def external(comparisons, idx, totals, parts):
    out = {}
    for corpus, pool in comparisons.items():
        mask = idx[corpus]
        v1, arrays1 = pool.rounds(totals["V1"][mask])
        result = {"V1": v1}
        targets = {"total": totals["V2"]}
        if corpus == "screen":
            targets.update(parts)
        for name, values in targets.items():
            v2, arrays2 = pool.rounds(values[mask])
            for t in ("r1", "r2", "mean"):
                v2[t]["auc_minus_v1"] = difference(
                    arrays2[t]["auc"], arrays1[t]["auc"], v2[t]["auc"], v1[t]["auc"]
                )
                v2[t]["ties_minus_v1"] = difference(
                    arrays2[t]["ties"], arrays1[t]["ties"], v2[t]["ties"], v1[t]["ties"]
                )
            result[name] = v2
        out[corpus] = result
    return out


def gate_decisions(info, choice):
    stability = info["stability"]
    modal = info["distribution"]["V2"]["leverage"]["largest_bin_share"]["estimate"]
    icc = stability["delta"]["ICC"]["estimate"]
    noise = stability["delta"]["SEM/SD_between"]["estimate"]
    flip_ci = {r: stability["delta"][r]["ci95"][1] for r in RULES}
    selected = choice.get("floor_rule")
    improve = {r: hi is not None and hi < 0 for r, hi in flip_ci.items()}
    if selected == "both":
        floor_ok = all(improve.values())
    else:
        floor_ok = improve[selected]
    a = info["external"]["screen"]["total"]["mean"]["auc_minus_v1"]
    auc_options = {
        "point": (a["estimate"], 0),
        "ci_zero": (a["ci95"][0], 0),
        "ci_minus_003": (a["ci95"][0], -0.03),
    }
    auc_value, limit = auc_options[choice["auc_rule"]]
    missing_low = info["missing_and_cost"]["delta_missing"]["ci95"][0]
    checks = {
        "a_leverage": modal is not None and modal < 0.65,
        "b_stability": (
            icc is not None and noise is not None and icc >= 0 and noise < 0
        )
        or floor_ok,
        "c_accept_reject": auc_value is not None and auc_value >= limit,
        "d_missing": missing_low is not None and missing_low <= 0,
    }
    return {
        "choice": choice,
        "checks": {k: "Pass" if ok else "Iterate" for k, ok in checks.items()},
        "overall": "Pass" if all(checks.values()) else "Iterate",
    }


def compute(papers, v1, v2, draws=B):
    panel = Panel(papers, draws)
    cells = {}
    for name, data in (("V1", v1), ("V2", v2)):
        cells[name] = [
            [data[(p["corpus"], p["id"], rnd)] for rnd in ("r1", "r2")] for p in papers
        ]
    common = np.array(
        [
            all(r["status"] == "valid" for r in (*first, *second))
            for first, second in zip(cells["V1"], cells["V2"])
        ]
    )
    idx = {
        c: np.array([p["corpus"] == c for p in papers]) for c in ("screen", "ccf_dev")
    }
    panels = {c: panel.sub(mask) for c, mask in idx.items()}
    comparisons = {c: Comparisons(sub, c) for c, sub in panels.items()}
    out = {
        "bootstrap_replicates": draws,
        "registered_papers": len(papers),
        "paired_four_valid": int(common.sum()),
        "by_corpus": {},
        "missing_and_cost": {},
        "distribution": {},
        "stability": {},
        "item_diagnostics": item_table(panel, panels, idx, comparisons, cells["V2"]),
    }
    for c, m in idx.items():
        out["by_corpus"][c] = {
            "registered": int(m.sum()),
            "paired_four_valid": int((m & common).sum()),
            "pairs_registered": comparisons[c].n,
        }
    stability_draws, missing_draws, totals = {}, {}, {}
    parts = {}
    for name in ("V1", "V2"):
        score, floors, extra = pool_arrays(cells[name], common, name)
        totals[name] = score[:, :, 0]
        detail = {
            k: distribution(
                panel, score[:, :, j], 16 if j == 0 else 4, 0.5 if name == "V1" else 1
            )
            for j, k in enumerate(LABELS)
        }
        if name == "V2":
            parts = extra
            detail.update({k: distribution(panel, v, 8, 1) for k, v in extra.items()})
        out["distribution"][name] = detail
        out["stability"][name], stability_draws[name] = stability(panel, score, floors)
        out["missing_and_cost"][name], missing_draws[name] = missingness(
            panel, cells[name]
        )
    out["stability"]["delta"] = {}
    for k in ("ICC", "SEM/SD_between", *RULES):
        v1key = "four_ge_2" if k in RULES else k
        out["stability"]["delta"][k] = difference(
            stability_draws["V2"][k],
            stability_draws["V1"][v1key],
            out["stability"]["V2"][k],
            out["stability"]["V1"][v1key],
        )
    out["external"] = external(comparisons, idx, totals, parts)
    miss = out["missing_and_cost"]
    miss["delta_missing"] = difference(
        missing_draws["V2"],
        missing_draws["V1"],
        miss["V2"]["missing_rate"],
        miss["V1"]["missing_rate"],
    )
    return out


def analyze(work=WORK):
    lock = read(work / "results.lock.json")
    for name in (
        "request_plan.json",
        "papers.json",
        "v1.json",
        "results.json",
        "budget.json",
    ):
        if digest((work / name).read_bytes()) != lock[name]:
            raise ValueError(f"封存资产指纹不符 {name}")
    plan, papers = read(work / "request_plan.json"), read(work / "papers.json")
    if any(
        digest((HERE / name).read_bytes()) != h
        for name, h in plan["protocol_sha256"].items()
    ):
        raise ValueError("清单或统计程序与预登记不符")
    baseline, results = read(work / "v1.json"), read(work / "results.json")
    if set(results) != {s["custom_id"] for s in plan["slots"]}:
        raise ValueError("V2 回执名单不完整")
    v1 = {tuple(k.split("/")): v for k, v in baseline.items()}
    v2 = {}
    for slot in plan["slots"]:
        r = results[slot["custom_id"]]
        if any(r[k] != slot[k] for k in ("custom_id", "corpus", "paper_id", "round")):
            raise ValueError("V2 槽位错配")
        v2[r["corpus"], r["paper_id"], r["round"]] = r
    out = compute(papers, v1, v2)
    ledger = read(work / "budget.json")
    groups = ledger["groups"]
    if Decimal(out["missing_and_cost"]["V2"]["known_batch_usd"]) != sum(
        Decimal(g["known_usd"]) for g in groups.values()
    ):
        raise ValueError("逐条实花与账本不符")
    response_ids = [r["response_id"] for r in results.values() if r.get("response_id")]
    out.update(
        study_id=plan["study_id"],
        execution={
            "registered_slots": len(plan["slots"]),
            "submitted_slots": sum(g["requests"] for g in groups.values()),
            "distinct_response_ids": len(set(response_ids)),
            "reused_ids": sum(n > 1 for n in Counter(response_ids).values()),
            "estimated_usd": plan["estimated_usd"],
            "reserved_usd": plan["reserve_usd"],
            "cap_usd": plan["cap_usd"],
            "known_usd": out["missing_and_cost"]["V2"]["known_batch_usd"],
            "unknown_bills": out["missing_and_cost"]["V2"]["unknown_bills"],
            "groups": groups,
        },
    )
    design = read(HERE / "decision.json")
    variants = [
        gate_decisions(out, {"auc_rule": a, "floor_rule": f})
        for a in design["auc_rules"]
        for f in design["floor_rules"]
    ]
    choice_path = work / "decision-choice.json"
    if choice_path.is_file():
        choice = read(choice_path)
        out["decision"] = gate_decisions(out, choice)
    else:

        def unanimous(values):
            vals = set(values)
            return vals.pop() if len(vals) == 1 else "口径待定"

        out["decision"] = {
            "choice": None,
            "overall": unanimous(v["overall"] for v in variants),
            "checks": {
                k: unanimous(v["checks"][k] for v in variants)
                for k in variants[0]["checks"]
            },
        }
    out["decision"]["sensitivity"] = variants
    from .report import render

    dump(work / "summary.json", out)
    write_bytes(work / "report.md", render(out).encode())
    return out
