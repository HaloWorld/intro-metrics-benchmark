from collections import Counter
from decimal import Decimal

import numpy as np

from evaluation.reliability_audit.cohorts import read, seal
from publication_review.storage import digest, dump, write_bytes

from .diagnostics import costing, gradients, missing, type_checks
from .external import external
from .human import human_after_seal
from .protocol import HERE, SLOTS, WORK
from .reliability import aggregate, curve, medoid_analysis
from .runner import verify_results
from .statistics import Panel


def gate(summary, rules):
    decision = rules["decision"]
    k = summary["curves"]["4"]
    auc = summary["external"]["accept"]

    def less(x, v):
        return x is not None and x < v

    def at_most(x, v):
        return x is not None and x <= v

    def at_least(x, v):
        return x is not None and x >= v

    half = less(
        k["halfwidth"]["estimate"], rules["halfwidth_upper_exclusive"]
    ) and less(k["sem"]["estimate"], decision["sem_upper_exclusive"])
    jump = at_most(k["jump_1"]["exact_upper95"], decision["jump_exact_upper_max"])
    flip = less(k["band_flip"]["ci95"][1], decision["flip_ci_upper_exclusive"])
    low = auc["levels"]["k4_mean"]["ci95"][0]
    signal = (
        low is not None
        and low > decision["auc_lower95_exclusive"]
        and at_least(
            auc["delta"]["k4_mean-k1"]["estimate"], decision["k4_minus_k1_auc_minimum"]
        )
    )
    availability = all(
        at_least(k[f"{g}_available"]["estimate"], decision["availability_minimum_each"])
        for g in "ab"
    )
    checks = {
        "error_precision_or_rare_jump": half or jump,
        "advice_flip": flip,
        "external_auc": signal,
        "availability": availability,
    }
    return {
        "recommendation": "Go" if all(checks.values()) else "Conditional Go",
        "criteria": checks,
        "halfwidth_pass": half,
        "rare_jump_pass": jump,
        "rules": decision,
    }


def paper_display(g, i, side):
    rnd = int(g["medoid"][i])
    if rnd < 0:
        return {"valid_runs": int(g["n"][i]), "score": None}
    return {
        "valid_runs": int(g["n"][i]),
        "score": g["avg"][i].tolist(),
        "band": int(g["band"][i]),
        "medoid_slot": side + str(rnd + 1),
        "medoid_scores": g["representative"][i].tolist(),
        "warnings": g["warning"][i].astype(bool).tolist(),
    }


def compute(papers, results, plan, human, draws=None):
    rules = plan["rules"]
    panel = Panel(
        papers, rules["bootstrap_draws"] if draws is None else draws, rules["seed"]
    )
    rr = {(r["paper_id"], r["slot"]): r for r in results.values()}
    records = [[rr[p["id"], n] for n in SLOTS] for p in papers]
    if len(rr) != len(results) or any(
        r["custom_id"] != s["custom_id"]
        or r["paper_id"] != s["paper_id"]
        or r["slot"] != s["slot"]
        for s in plan["slots"]
        for r in [results[s["custom_id"]]]
    ):
        raise ValueError("回执与论文轮次不符")
    scores = np.array(
        [
            [
                [r["total"], *r["dims"]] if r["status"] == "valid" else [np.nan] * 5
                for r in row
            ]
            for row in records
        ]
    )
    recognized = np.array(
        [[r["status"] == "recognized" for r in row] for row in records]
    )
    ratings = np.array(
        [
            human["papers"][p["id"]]["mean"]
            if human["papers"][p["id"]]["mean"] is not None
            else np.nan
            for p in papers
        ]
    )
    curves = {}
    aggregates = {}
    readings = {n: (scores[:, i, 0], recognized[:, i]) for i, n in enumerate(SLOTS)}
    for label, m in rules["minimum_valid"].items():
        k = int(label.split("_")[0])
        arm = {}
        for side, start in (("a", 0), ("b", 4)):
            g = aggregate(scores[:, start : start + 4], k, m)
            arm[side] = g
            if label in ("3", "4"):
                readings["k" + label + side] = (
                    g["avg"][:, 0],
                    recognized[:, start : start + k].any(1),
                )
        aggregates[label] = arm
        curves[label] = curve(panel, arm["a"], arm["b"])
    primary = aggregates["4"]
    ids = [r["response_id"] for row in records for r in row if r.get("response_id")]
    repeated = sum(
        len(v) - len(set(v))
        for row in records
        for v in [[r["response_id"] for r in row if r.get("response_id")]]
    )
    summary = {
        "registered": len(papers),
        "bootstrap_draws": len(panel.w) - 1,
        "strata": dict(Counter(p["edition"] + "/" + p["tier"] for p in papers)),
        "curves": curves,
        "medoid": {
            l: medoid_analysis(panel, aggregates[l]["a"], aggregates[l]["b"])
            for l in ("4", "4_complete")
        },
        "external": external(panel, readings, ratings),
        "gradients": gradients(panel, primary, ratings),
        "types": type_checks(panel, primary, read(HERE / "cluster_reference.json")),
        "missing": missing(panel, records, primary),
        "cost": costing(panel, records, {s["custom_id"]: s for s in plan["slots"]}),
        "human": {
            **{k: v for k, v in human.items() if k != "papers"},
            "with_score": int(np.isfinite(ratings).sum()),
            "registered": len(papers),
        },
        "response_identifiers": {
            "present": len(ids),
            "unique": len(set(ids)),
            "within_paper_reuse_extra_slots": repeated,
            "papers_with_eight_distinct": sum(
                len({r["response_id"] for r in row if r.get("response_id")}) == 8
                for row in records
            ),
        },
    }
    summary["decision"] = gate(summary, rules)
    perpaper = [
        {
            "id": p["id"],
            "edition": p["edition"],
            "tier": p["tier"],
            "type": p["type"],
            "human": human["papers"][p["id"]],
            "slots": {
                r["slot"]: {
                    "status": r["status"],
                    "response_id": r.get("response_id"),
                    "redaction": r.get("redaction", False),
                }
                for r in records[i]
            },
            **{side: paper_display(g, i, side) for side, g in primary.items()},
        }
        for i, p in enumerate(papers)
    ]
    return summary, perpaper


def analyze(work=WORK):
    plan, results = verify_results(work)
    papers = read(work / "papers.json")
    human = human_after_seal(work, papers)
    s, rows = compute(papers, results, plan, human)
    ledger = read(work / "budget.json")
    if Decimal(s["cost"]["known_usd"]) != sum(
        Decimal(g["known_usd"]) for g in ledger["groups"].values()
    ):
        raise ValueError("总费用与各批回执不符")
    jobids = {}
    for slot, entry in ledger["groups"].items():
        job = read(work / "batch-cache" / slot / entry["input_sha"] / "state.json")
        jobids[slot] = {
            "id": job["job_id"],
            "status": job["status"],
            "counts": job.get("counts"),
        }
    if set(jobids) != set(SLOTS) or len({j["id"] for j in jobids.values()}) != 8:
        raise ValueError("八个批次身份不独立")
    s["execution"] = {
        "study_id": plan["study_id"],
        "requests": len(plan["slots"]),
        "budget": ledger,
        "jobs": jobids,
        "scan": plan["scan"],
        "waves": plan["waves"],
        "scores_lock_sha256": digest((work / "scores.lock.json").read_bytes()),
    }
    seal(work / "paper-audit.json", rows)
    from .report import render

    dump(work / "summary.json", s)
    write_bytes(work / "report.md", render(s).encode())
    return s
