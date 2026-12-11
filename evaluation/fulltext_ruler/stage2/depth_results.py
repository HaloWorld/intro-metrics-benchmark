"""Offline reconciliation and same-paper depth comparison on the locked development cohorts."""

from collections import Counter
from decimal import Decimal as D
from math import isclose, lcm
from statistics import correlation, mean
import json
import numpy as np

from ..archive_inputs import archive_selections
from .. import statistics as st
from ..stage1 import evaluation as base, protocol as original
from . import depth_metrics as dm, review_metrics as met
from .batch import actual
from .common import read, digest
from .depth_files import MEDIUM, OLD, ROOT, bound_file, old_responses, path, roster, save
from .depth_dispatch import assessment, bindings, preflight
from .review_files import OLD_SUMMARY_SHA, original_text
from .review_protocol import parse_output
from .review_results import rank_of, pairwise_auc

ARMS = ("medium", "high")
TIER = ("Oral", "Spotlight", "Poster", "Reject")


def dist(vals):
    vals = [float(x) for x in vals if x is not None]
    if not vals:
        return {"n": 0, "mean": None, "p50": None, "p90": None, "max": None}
    return {
        "n": len(vals),
        "mean": mean(vals),
        "p50": float(np.percentile(vals, 50)),
        "p90": float(np.percentile(vals, 90)),
        "max": max(vals),
    }


def settled_data(ms, dry, pre):
    rows, jobs = {}, {}
    for group, ids in dry["groups"].items():
        folder = "jobs/" + group + "/"
        if not path(folder + "state.json").exists():
            continue
        if not path(folder + "settled.json").exists():
            raise ValueError("await outstanding Batch " + group)
        state = read(path(folder + "state.json"))
        j = read(path(folder + "provider.json"))
        if (
            state["ids"] != ids
            or j["input_file_id"] != state["file_id"]
            or j["id"] != state["id"]
            or j["metadata"]["stage2c_digest"] != state["sha256"]
            or j["id"] in jobs
        ):
            raise ValueError("unbound or duplicate Batch")
        jobs[j["id"]] = {
            "group": group,
            "status": j["status"],
            "bytes": state["bytes"],
            "n": len(ids),
            "counts": j["request_counts"],
            "created_at": j["created_at"],
            "completed_at": j.get("completed_at"),
            "terminal_at": next(
                (j[x] for x in ("completed_at", "failed_at", "cancelled_at", "expired_at") if j.get(x)),
                None,
            ),
        }
        originals = {}
        for ff in ("output_file_id", "error_file_id"):
            if j.get(ff):
                for line in path(folder + ff + ".jsonl").read_bytes().splitlines():
                    rr = json.loads(line)
                    cid = rr["custom_id"]
                    if cid not in ids or cid in originals:
                        raise ValueError("unexpected official output")
                    originals[cid] = rr
        for cid in ids:
            if cid in rows:
                raise ValueError("duplicate billed row")
            raw = (originals.get(cid, {}).get("response") or {}).get("body") or {}
            rec = read(path("receipts/" + cid + ".json"))
            if (
                rec["custom_id"] != cid
                or rec["job_id"] != j["id"]
                or rec["sha256"] != ms[cid]["sha256"]
                or rec["sha256"] != pre["counts"][cid]["sha256"]
                or rec["original_text"] != original_text(raw)
                or rec["usage"] != raw.get("usage")
                or rec["response_id"] != raw.get("id")
                or rec["transport"] != raw.get("status", "failed_or_missing")
                or rec["created_at"] != raw.get("created_at")
                or rec["completed_at"] != raw.get("completed_at")
            ):
                raise ValueError("official receipt replay mismatch " + cid)
            if raw.get("usage") and (
                actual(raw["usage"]) != D(rec["usd"])
                or raw["model"] != original.MODEL
                or raw["reasoning"]["effort"] != "high"
                or actual(raw["usage"]) > D(pre["counts"][cid]["reserved"])
            ):
                raise ValueError("charge or effort mismatch")
            rows[cid] = rec
    response_ids = [x["response_id"] for x in rows.values() if x["response_id"]]
    if len(response_ids) != len(set(response_ids)):
        raise ValueError("duplicate provider response")
    return rows, jobs


def accounting(rec, m, semantic, official_input, reserved=None):
    u = rec["usage"]
    dur = None
    if rec.get("completed_at") is not None and rec.get("created_at") is not None:
        dur = rec["completed_at"] - rec["created_at"]
    usd = actual(u) if u else None
    return {
        "blind_id": m["blind_id"],
        "rep": m["rep"],
        "job_id": rec["job_id"],
        "response_id": rec.get("response_id"),
        "transport": rec["transport"],
        "semantic": semantic,
        "created_at": rec.get("created_at"),
        "completed_at": rec.get("completed_at"),
        "response_seconds": dur,
        "input_tokens": u["input_tokens"] if u else None,
        "output_tokens": u["output_tokens"] if u else None,
        "cache_write_tokens": u["input_tokens_details"].get("cache_write_tokens", 0) if u else None,
        "cached_tokens": u["input_tokens_details"]["cached_tokens"] if u else None,
        "reasoning_tokens": (u.get("output_tokens_details") or {}).get("reasoning_tokens")
        if u
        else None,
        "official_input_tokens": official_input,
        "reserved_usd": reserved,
        "actual_batch_usd": str(usd) if usd is not None else None,
        "equivalent_sync_usd": str(2 * usd) if usd is not None else None,
    }


def totals(rows):
    seen = [r for r in rows if r["actual_batch_usd"] is not None]
    n = len(seen)
    base_usd = sum((D(r["actual_batch_usd"]) for r in seen), D(0))
    n_papers = len({r["blind_id"] for r in seen})
    return {
        "submitted": len(rows),
        "known_usage": n,
        "unique_papers": n_papers,
        "status": dict(Counter(r["semantic"] for r in rows)),
        "transport": dict(Counter(r["transport"] for r in rows)),
        "actual_batch_usd": str(base_usd),
        "equivalent_sync_usd": str(2 * base_usd),
        "usd_per_request_batch": float(base_usd / n) if n else None,
        "usd_per_request_sync": float(2 * base_usd / n) if n else None,
        "usd_per_paper_including_reruns_batch": float(base_usd / n_papers) if n_papers else None,
        "usd_per_paper_including_reruns_sync": float(2 * base_usd / n_papers) if n_papers else None,
        "input_tokens": dist(r["input_tokens"] for r in seen),
        "output_tokens": dist(r["output_tokens"] for r in seen),
        "reasoning_tokens": dist(r["reasoning_tokens"] for r in seen),
        "response_seconds": dist(r["response_seconds"] for r in seen),
        "input_matches": sum(r["input_tokens"] == r["official_input_tokens"] for r in seen),
        "per_request_cost_usd": dist(r["actual_batch_usd"] for r in seen),
    }


def score_column(m, method):
    return {k: v[method] for k, v in m.items() if method in v}


def evaluate():
    from .depth_report import render

    dry, ms = bindings()
    pre = preflight()
    canary = read(path("canary.json"))
    high, jobs = settled_data(ms, dry, pre)
    partial = not canary["pass"] and len(high) == 5
    if not partial and (not canary["pass"] or len(high) != 157):
        raise ValueError("unsettled experiment")
    p = [x | {"complete": True, "ratings": x["bound_scores"]} for x in roster()]
    meta = {x["blind_id"]: x for x in p}
    ss = read(bound_file(MEDIUM, "summary.json", OLD_SUMMARY_SHA))
    mb = read(
        bound_file(
            MEDIUM, "billing-reconciliation.json", ss["file_sha256"]["billing-reconciliation.json"]
        )
    )
    historical = read(bound_file(MEDIUM, "evaluation.json", ss["file_sha256"]["evaluation.json"]))
    raw = old_responses(mb)
    recs = {a: {"r1": {}, "r2": {}} for a in ARMS}
    diags = {a: {} for a in ARMS}
    bills = {a: {} for a in ARMS}
    packets = {}
    for cid, m in ms.items():
        k = m["blind_id"]
        rep = m["rep"]
        if k not in packets:
            packets[k] = read(bound_file(OLD, "packets/" + k + ".json", m["packet_sha256"]))
        pkt = packets[k]
        mid = m["medium_id"]
        prev = raw[mid]["response"]["body"]
        mr = read(MEDIUM / "receipts" / (mid + ".json"))
        old = mb["per_request"][mid]
        answer = parse_output(original_text(prev))
        state = original.check_answer("B", answer, pkt, [])
        if (
            state != old["semantic"]
            or historical[meta[k]["cohort"]]["status_per_request"][mid] != state
            or prev["model"] != original.MODEL
            or prev["reasoning"]["effort"] != "medium"
            or prev["id"] != mr["response_id"]
            or mr["sent_sha256"] != m["medium_sent_sha256"]
            or mr["job_id"] != old["job_id"]
            or answer != mr["answer"]
            or actual(prev["usage"]) != D(old["usd"])
        ):
            raise ValueError("historical source or semantic mismatch " + mid)
        rb = {
            "job_id": mr["job_id"],
            "response_id": prev["id"],
            "transport": prev["status"],
            "usage": prev["usage"],
            "created_at": prev.get("created_at"),
            "completed_at": prev.get("completed_at"),
        }
        bills["medium"][mid] = accounting(rb, m, state, old["official_input_tokens"])
        if state == "scored":
            recs["medium"][rep][k] = answer["result"]
            diags["medium"][mid] = dm.audit(pkt, original.citation_diagnostics("B", answer, pkt, []))
        if cid in high:
            hr = high[cid]
            state, res, diag = assessment(hr, pkt)
            counts = pre["counts"][cid]
            bills["high"][cid] = accounting(hr, m, state, counts["input_tokens"], counts["reserved"])
            if state == "scored":
                recs["high"][rep][k] = res
                diags["high"][cid] = dm.audit(pkt, diag)

    def group_by_round(a, rep):
        return totals([r for r in bills[a].values() if r["rep"] == rep])

    rates = read(ROOT / "local/fulltext-ruler-stage0/summary.json")["engineering"][
        "rates_usd_per_million"
    ]
    if rates["Batch"] != {"cache_write": 1.25, "cached_input": 0.05, "input": 1, "output": 5} or any(
        D(str(rates["Sync"][k])) != 2 * D(str(v)) for k, v in rates["Batch"].items()
    ):
        raise ValueError("sync tariff drift")
    billing = {
        "limit_usd": "18.0",
        "ceiling_usd": pre["ceiling_usd"],
        "rates_per_million": {a: rates[a] for a in ("Batch", "Sync")},
        "by_arm": {a: totals(list(bills[a].values())) for a in ARMS},
        "by_round": {a: {r: group_by_round(a, r) for r in ("r1", "r2")} for a in ARMS},
        "stage2c_jobs": jobs,
        "per_request": bills,
        "stage2c_actual_usd": totals(list(bills["high"].values()))["actual_batch_usd"],
        "unknown_usage_reserve_usd": str(
            sum(
                (D(v["reserved_usd"]) for v in bills["high"].values() if v["actual_batch_usd"] is None),
                D(0),
            )
        ),
        "unsubmitted_planned_upper_usd": str(
            sum((D(pre["counts"][cid]["reserved"]) for cid in ms if cid not in high), D(0))
        ),
        "stage2c_batch_span_seconds": max(j["terminal_at"] for j in jobs.values())
        - min(j["created_at"] for j in jobs.values()),
        "cost_basis": "official Batch response usage; Sync is a repricing of the same observed cache categories. Only high is new spend.",
    }
    if (
        D(billing["stage2c_actual_usd"])
        + D(billing["unknown_usage_reserve_usd"])
        + D(billing["unsubmitted_planned_upper_usd"])
        >= 18
    ):
        raise ValueError("budget fuse")
    save("billing-reconciliation.json", billing)
    save("audit/citations.json", diags)
    groups = {
        "main": [x for x in p if x["cohort"] == "main"],
        "pdf": [x for x in p if x["cohort"] == "pdf"],
        "iclr2025_pdf": [x for x in p if x["cohort"] == "pdf" and x["edition"] == "ICLR-2025"],
    }
    ev = {
        "status": "stopped_at_canary" if partial else "complete",
        "canary": canary,
        "cohorts": {},
        "transfer": {},
        "cases": [],
        "primary": "equal",
        "methods": list(dm.METHODS),
        "stratified_bootstrap_draws": st.REPS,
        "cohort_sha256": dry["roster_sha256"],
        "risk_coding": "penalty: 0/1/2/1 for none/minor/major/uncertain; risk Ridge uses 0/1/2 and train-only imputation of uncertain",
        "intervals": "1999 within-edition, tier-stratified paper bootstrap draws, fixed OOF predictions; delta on common papers",
        "quote_modes": list(dm.MODES),
    }
    maps = {}
    fitlog = {}
    for name in ("main", "pdf"):
        maps[name] = {}
        fitlog[name] = {}
        for a in ARMS:
            if partial and a == "high":
                maps[name][a] = {
                    r: {
                        k: dm.transparent(v) for k, v in recs[a][r].items() if meta[k]["cohort"] == name
                    }
                    for r in ("r1", "r2")
                }
                continue
            maps[name][a], fitlog[name][a] = dm.score_maps(groups[name], recs[a])
            if a == "medium":
                for rep, v in maps[name][a].items():
                    ref = historical[name]["arms"]["B"]["scores_" + rep]
                    if set(ref) != set(v) or any(
                        not isclose(z[old_key], v[k][new_key], abs_tol=1e-9)
                        for k, z in ref.items()
                        for old_key, new_key in (
                            ("equal", "equal"),
                            ("direct", "direct"),
                            ("oof_ridge", "oof_ridge_a1"),
                            ("oof_ridge_plus_risks", "oof_ridge_plus_risks_a1"),
                        )
                    ):
                        raise ValueError("Stage 1B archived metric replay")
    keys25 = {v["blind_id"] for v in groups["iclr2025_pdf"]}
    maps["iclr2025_pdf"] = {
        a: {r: {k: x for k, x in v.items() if k in keys25} for r, v in m.items()}
        for a, m in maps["pdf"].items()
    }
    save("audit/folds.json", fitlog)
    save("paper-scores.json", maps)
    for name, g in groups.items():
        keys = {v["blind_id"] for v in g}
        stab = [x for x in g if x["stability"]]
        out = ev["cohorts"][name] = {
            "n": len(g),
            "scores": {},
            "paired": {},
            "calibration": {},
            "stability": {},
            "quotes": {},
            "status_by_tier": {},
            "strict_equal": {},
            "human": st.human_baseline(g)["pooled_within_edition"]
            | {"single_auc": base.single_auc(g)["pooled_within_edition"]},
        }
        for arm in ARMS:
            data = maps[name][arm]
            out["status_by_tier"][arm] = {}
            for r in ("r1", "r2"):
                t = {}
                for tier in TIER:
                    ids = [
                        x["blind_id"] for x in g if x["tier"] == tier and (r == "r1" or x["stability"])
                    ]
                    entries = [
                        v["semantic"]
                        for v in bills[arm].values()
                        if v["blind_id"] in ids and v["rep"] == r
                    ]
                    t[tier] = {
                        "planned": len(ids),
                        "submitted": len(entries),
                        "states": dict(Counter(entries)),
                    }
                out["status_by_tier"][arm][r] = t
            audit = {
                r: {
                    bills[arm][k]["blind_id"]: d
                    for k, d in diags[arm].items()
                    if bills[arm][k]["blind_id"] in keys and bills[arm][k]["rep"] == r
                }
                for r in ("r1", "r2")
            }
            out["quotes"][arm] = {r: dm.audit_summary(list(z.values())) for r, z in audit.items()}
            if arm == "medium" and name in ("main", "pdf"):
                for rep, z in out["quotes"][arm].items():
                    baseline = historical[name]["arms"]["B"]["citation_audit"][rep]
                    raw_mode = z["modes"]["raw"]
                    if (
                        z["papers"] != baseline["score_attempts"]
                        or z["quotes"] != baseline["quotes"]
                        or raw_mode["exact"] != baseline["block_exact"]["count"]
                        or raw_mode["all_block_exact_papers"] != baseline["all_block_exact"]["count"]
                        or raw_mode["strict_papers"] != baseline["strict_papers"]["count"]
                    ):
                        raise ValueError("Stage 1B raw quotation audit replay")
            if partial and arm == "high":
                continue
            out["calibration"][arm] = met.calibration(g, recs[arm]["r1"])
            out["scores"][arm] = {m: met.single(g, score_column(data["r1"], m)) for m in dm.METHODS}
            eq = score_column(data["r1"], "equal")
            out["strict_equal"][arm] = {
                mode: met.single(
                    g, {k: eq[k] for k, x in audit["r1"].items() if x["strict_paper"][mode]}
                )
                for mode in ("raw", "nfkc_whitespace")
            }
            if name == "main":
                out["stability"][arm] = {}
                for m in dm.METHODS:
                    r1, r2 = (score_column(data[r], m) for r in ("r1", "r2"))
                    avg = {k: (r1[k] + r2[k]) / 2 for k in r1.keys() & r2.keys()}
                    out["stability"][arm][m] = base.stability(g, r1, r2) | {
                        "k1": met.single(stab, {k: r1[k] for k in avg}),
                        "k2": met.single(stab, avg),
                        "gain": met.contrast(stab, r1, avg),
                    }
        if not partial:
            out["paired"] = {
                m: met.contrast(
                    g,
                    score_column(maps[name]["medium"]["r1"], m),
                    score_column(maps[name]["high"]["r1"], m),
                )
                for m in dm.METHODS
            }
            out["paired_risk_and_value"] = met.paired_calibration(
                g, recs["medium"]["r1"], recs["high"]["r1"]
            )
    for arm in ARMS:
        if partial and arm == "high":
            continue
        ev["transfer"][arm] = {
            n.removeprefix("oof_"): met.transfer(
                groups["main"], groups["iclr2025_pdf"], recs[arm]["r1"], alpha, risk
            )
            for n, (risk, alpha) in dm.RIDGES.items()
        }
    for prefix in archive_selections()["comparison_cases"]:
        p0 = next(v for v in p if v["blind_id"].startswith(prefix))
        k = p0["blind_id"]
        g = "main" if p0["cohort"] == "main" else "iclr2025_pdf"
        eq = {a: score_column(maps[g][a]["r1"], "equal") for a in ARMS}
        overlap = eq["high"].keys() & eq["medium"].keys()
        row = {
            "blind_id": k,
            "cohort": g,
            "tier": p0["tier"],
            "human_mean": mean(p0["ratings"]),
            "reads": {},
            "common_n": len(overlap),
        }
        for a in ARMS:
            v = maps[g][a]["r1"].get(k)
            cid = k + ("-B-r1" if a == "medium" else "-Bhigh-r1")
            row["reads"][a] = {
                "state": bills[a].get(cid, {}).get("semantic", "not_submitted"),
                "scores": v,
                "rank": rank_of(eq[a], k) if a == "medium" or not partial else None,
                "rank_n": len(eq[a]),
                "common_rank": rank_of({i: eq[a][i] for i in overlap}, k) if not partial else None,
            }
        if k in overlap and not partial:
            row["equal_delta"] = eq["high"][k] - eq["medium"][k]
            row["rank_gain_common"] = (
                row["reads"]["medium"]["common_rank"] - row["reads"]["high"]["common_rank"]
            )
        ev["cases"].append(row)
    save("evaluation.json", ev)
    render(ev, billing, dry, pre)
    print(ev["status"], "billed", len(high), billing["stage2c_actual_usd"], flush=True)


def verify():
    dry, ms = bindings()
    pre = preflight()
    r = read(path("evaluation.json"))
    b = read(path("billing-reconciliation.json"))
    s = read(path("summary.json"))
    highs, jobs = settled_data(ms, dry, pre)
    cost = sum((actual(v["usage"]) for v in highs.values() if v["usage"]), D(0))
    if cost != D(b["stage2c_actual_usd"]) or len(highs) != s["submitted"] or s["status"] != r["status"]:
        raise ValueError("billing mismatch")
    for arm, rows in b["per_request"].items():
        seen = [v for v in rows.values() if v["actual_batch_usd"] is not None]
        categories = {
            "input": sum(
                v["input_tokens"] - v["cached_tokens"] - v["cache_write_tokens"] for v in seen
            ),
            "cached_input": sum(v["cached_tokens"] for v in seen),
            "cache_write": sum(v["cache_write_tokens"] for v in seen),
            "output": sum(v["output_tokens"] for v in seen),
        }
        for route, field in (("Batch", "actual_batch_usd"), ("Sync", "equivalent_sync_usd")):
            rates = b["rates_per_million"][route]
            total = sum(amount * D(str(rates[k])) for k, amount in categories.items()) / 1_000_000
            if total != D(b["by_arm"][arm][field]):
                raise ValueError("token-category reconciliation " + arm + "/" + route)
    maps = read(path("paper-scores.json"))
    papers = roster()
    count = 0
    for group in ("main", "iclr2025_pdf"):
        g = (
            [p for p in papers if p["cohort"] == "main"]
            if group == "main"
            else [p for p in papers if p["cohort"] == "pdf" and p["edition"] == "ICLR-2025"]
        )
        for arm, results in r["cohorts"][group]["scores"].items():
            for mode, x in results.items():
                values = score_column(maps[group][arm]["r1"], mode)
                gp = [p for p in g if p["blind_id"] in values]
                pred = [values[p["blind_id"]] for p in gp]
                human = [mean(p["bound_scores"]) for p in gp]
                if len(gp) < 3 or len(set(pred)) < 2:
                    continue
                copies = lcm(*(len(p["bound_scores"]) for p in gp))
                expanded = [v for v in pred for _ in range(copies)]
                votes = [
                    grade
                    for p in gp
                    for grade in p["bound_scores"] * (copies // len(p["bound_scores"]))
                ]
                pos = [v for v, p in zip(pred, gp) if p["tier"] != "Reject"]
                neg = [v for v, p in zip(pred, gp) if p["tier"] == "Reject"]
                h = [v for v, p in zip(pred, gp) if p["tier"] in ("Oral", "Spotlight")]
                posters = [v for v, p in zip(pred, gp) if p["tier"] == "Poster"]
                checks = {
                    "rho_mean": correlation(pred, human, method="ranked"),
                    "rho_one": correlation(expanded, votes, method="ranked"),
                    "auc": pairwise_auc(pos, neg),
                    "high_auc": pairwise_auc(h, posters),
                }
                for key, expected in checks.items():
                    observed = x[key]["value"]
                    if (
                        (expected is None) != (observed is None)
                        or expected is not None
                        and not isclose(expected, observed, abs_tol=1e-10)
                    ):
                        raise ValueError(
                            "independent rank verification " + str((group, arm, mode, key))
                        )
                count += 1
    save(
        "closeout.json",
        {
            "passed": True,
            "status": r["status"],
            "n_verified_scores": count,
            "metrics_each": ["rho_mean", "rho_one", "auc", "high_auc"],
            "unique_billed_requests": len(highs),
            "usd": str(cost),
            "jobs": len(jobs),
            "cohort_sha256": dry["roster_sha256"],
            "sha256": {
                f: digest(path(f))
                for f in (
                    "report.md",
                    "summary.json",
                    "evaluation.json",
                    "billing-reconciliation.json",
                    "tests.log",
                    "preflight.json",
                    "canary.json",
                    "request-manifest.json",
                    "claims-bindings.json",
                )
            },
        },
    )
    print("verified", len(highs), "receipts", count, "score columns", flush=True)
