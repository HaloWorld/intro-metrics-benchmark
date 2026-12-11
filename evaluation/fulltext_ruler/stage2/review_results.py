"""Reconcile official receipts and evaluate the frozen developer cohorts offline."""

from collections import Counter
from decimal import Decimal as D
from statistics import correlation, mean
import json
from math import isclose, lcm
from ..archive_inputs import archive_selections
from .common import digest, read
from .batch import actual
from .review_files import (
    output,
    save,
    roster,
    OLD,
    HISTORY,
    OLD_SUMMARY_SHA,
    bound_file,
    original_text,
)
from .review_protocol import ARMS
from . import review_metrics as met
from .review_dispatch import checked
from .. import statistics as st
from ..stage1 import evaluation as base
from ..stage1.protocol import AXES

OLD_ARMS = ("B", "D")
COHORTS = ("main", "pdf", "iclr2025_pdf")
PAIRS = (("B", "B2"), ("B2", "D2"), ("D", "D2"))


def bill(manifest, dry, pre):
    from .review_dispatch import effective_groups

    states = {}
    jobs = {}
    raw = {}
    receipts = {}
    total = D(0)
    unknown = D(0)
    for name, ids in effective_groups(dry).items():
        path = output("jobs/" + name + "/state.json")
        if not path.exists():
            continue
        state = read(path)
        if state["ids"] != ids or not state.get("id") or state["id"] in jobs:
            raise ValueError("unsettled or ambiguous job identity")
        provider = read(output("jobs/" + name + "/provider.json"))
        if provider.get("id") != state["id"] or provider.get("input_file_id") != state["file_id"]:
            raise ValueError("provider identity mismatch")
        jobs[state["id"]] = {
            "group": name,
            "status": provider["status"],
            "submitted": len(ids),
            "bytes": state["bytes"],
            "counts": provider["request_counts"],
        }
        for field in ("output_file_id", "error_file_id"):
            if provider.get(field):
                f = output("jobs/" + name + "/" + field + ".jsonl")
                for line in f.read_bytes().splitlines():
                    r = json.loads(line)
                    k = r["custom_id"]
                    if k in raw or k not in ids:
                        raise ValueError("duplicate or cross-batch original")
                    raw[k] = r
        for k in ids:
            if k in states:
                raise ValueError("duplicate billing assignment")
            states[k] = state["id"]
    response_ids = set()
    for k, job in states.items():
        r = read(output("receipts/" + k + ".json"))
        b = ((raw.get(k) or {}).get("response") or {}).get("body") or {}
        u = b.get("usage")
        m = manifest[k]
        if (
            r["job_id"] != job
            or r["sha256"] != m["sha256"]
            or r["original_text"] != original_text(b)
            or u != r["usage"]
            or r["response_id"] != b.get("id")
        ):
            raise ValueError("billing/receipt hash mismatch")
        usd = actual(u) if u else None
        reserve = D(pre["counts"][k]["reserved"])
        if u:
            if not b["id"] or b["id"] in response_ids or usd > D(reserve) or usd != D(r["usd"]):
                raise ValueError("duplicate usage or uncovered charge")
            response_ids.add(b["id"])
            total += usd
        else:
            unknown += reserve
        receipts[k] = {
            "arm": m["arm"],
            "rep": m["rep"],
            "job": job,
            "response_id": b.get("id"),
            "transport": r["transport"],
            "input_tokens": u["input_tokens"] if u else None,
            "cached_read_tokens": u["input_tokens_details"]["cached_tokens"] if u else None,
            "cache_write_tokens": u["input_tokens_details"].get("cache_write_tokens", 0) if u else None,
            "output_tokens": u["output_tokens"] if u else None,
            "reasoning_tokens_in_output": u.get("output_tokens_details", {}).get("reasoning_tokens")
            if u
            else None,
            "actual_usd": str(usd) if usd is not None else None,
            "reserved_usd": str(reserve),
            "matches_official_input_count": u["input_tokens"] == pre["counts"][k]["input_tokens"]
            if u
            else None,
        }
    if total + unknown >= D(32):
        raise ValueError("budget fuse")

    def group(rows):
        seen = [r for r in rows if r["actual_usd"] is not None]
        cost = sum((D(r["actual_usd"]) for r in seen), D(0))
        n = len(seen)
        return {
            "submitted": len(rows),
            "known_usage": n,
            "transport": dict(Counter(r["transport"] for r in rows)),
            "usd": str(cost),
            "token_totals": {
                key: sum(r[key] for r in seen) if all(r[key] is not None for r in seen) else None
                for key in (
                    "input_tokens",
                    "cached_read_tokens",
                    "cache_write_tokens",
                    "output_tokens",
                    "reasoning_tokens_in_output",
                )
            },
            "mean_input": mean(r["input_tokens"] for r in seen) if n else None,
            "mean_output": mean(r["output_tokens"] for r in seen) if n else None,
            "mean_cost_usd": float(cost / n) if n else None,
        }

    return {
        "limit_usd": "32.0",
        "ceiling_usd": pre["total_ceiling"],
        "official_counts": pre["requests"],
        "submitted": len(states),
        "planned": 314,
        "actual_usd": str(total),
        "unsettled_reserve_usd": str(unknown),
        "basis": "official Batch usage incl. cache writes/reads and reasoning output; no account-wide invoice",
        "usd_per_million_tokens_for_this_run": {
            "standard_input": "1.00",
            "cached_read": "0.05",
            "cache_write": "1.25",
            "output_including_reasoning": "5.00",
        },
        "long_context_requests": sum(
            r["input_tokens"] is not None and r["input_tokens"] > 272000 for r in receipts.values()
        ),
        "jobs": jobs,
        "by_arm": {a: group([r for r in receipts.values() if r["arm"] == a]) for a in ARMS},
        "by_round": {
            a + "-" + rep: group([r for r in receipts.values() if r["arm"] == a and r["rep"] == rep])
            for a in ARMS
            for rep in ("r1", "r2")
        },
        "n_input_count_matches": sum(
            r["matches_official_input_count"] is True for r in receipts.values()
        ),
        "per_request": receipts,
    }


def blanks():
    return {a: {"r1": {}, "r2": {}} for a in (*OLD_ARMS, *ARMS)}


def previous(roster_, records):
    summ = read(bound_file(HISTORY, "summary.json", OLD_SUMMARY_SHA))
    ev = read(bound_file(HISTORY, "evaluation.json", summ["file_sha256"]["evaluation.json"]))
    ledger = read(
        bound_file(
            HISTORY, "billing-reconciliation.json", summ["file_sha256"]["billing-reconciliation.json"]
        )
    )
    expected = {
        f"{p['blind_id']}-{a}-{r}": (p, a, r)
        for p in roster_
        for a in OLD_ARMS
        for r in (("r1", "r2") if p["stability"] else ("r1",))
    }
    seen = set()
    for statefile in (HISTORY / "receipts/transport").glob("*/state.json"):
        state = read(statefile)
        if not state.get("output"):
            continue
        for orig in read(statefile.parent / "output.json"):
            k = orig["custom_id"]
            if k not in expected:
                continue
            if k in seen:
                raise ValueError("duplicate archived result")
            seen.add(k)
            p, a, r = expected[k]
            b = orig["response"]["body"]
            if ledger["per_request"][k]["job_id"] != state["job_id"]:
                raise ValueError("unbound historical job")
            if ev[p["cohort"]]["status_per_request"][k] != "scored":
                continue
            rec = read(HISTORY / "receipts" / (k + ".json"))
            ans = json.loads(original_text(b))
            if (
                b["status"] != "completed"
                or b["model"] != "gpt-6.2-sol"
                or rec["response_id"] != b["id"]
                or rec["answer"] != ans
                or ans["status"] != "scored"
            ):
                raise ValueError("unbound historical score")
            records[a][r][p["blind_id"]] = ans["result"]
    if seen != set(expected):
        raise ValueError("missing legacy replies")
    return ev


def subset(m, keys):
    return {k: v for k, v in m.items() if k in keys}


def method_map(values, method):
    return {k: v[method] for k, v in values.items() if method in v}


def rank_of(mapping, k):
    if k not in mapping:
        return None
    x = mapping[k]
    return 1 + sum(v > x for v in mapping.values()) + (sum(v == x for v in mapping.values()) - 1) / 2


def evaluate():
    from .review_render import render

    roster_, cards = roster()
    papers = [p | {"ratings": p["bound_scores"], "complete": True} for p in roster_]
    manifest = read(output("request-manifest.json"))
    dry = read(output("dry-run.json"))
    pre = read(output("preflight.json"))
    canary = read(output("canary.json"))
    b = bill(manifest, dry, pre)
    save("billing-reconciliation.json", b)
    ev = {
        "status": "complete"
        if b["submitted"] == 314 and all(j["status"] == "completed" for j in b["jobs"].values())
        else "partial",
        "canary": canary,
        "cohorts": {},
        "definitions": {
            "rho_one": "paper-weighted reviewer draws and exact midranks",
            "intervals": "1999 same-paper bootstrap resamples stratified by edition and tier; fixed OOF predictions; within-edition correlation weighted by usable n, AUC by pair counts",
            "high_auc": "Oral or Spotlight versus Poster, within edition",
            "dual_track_60_40": "0.60*mean(originality,importance,community_value,prior_work_context)+0.40*mean(claim_support,experimental_soundness,clarity)",
            "risks": "none=0, minor=1, major=2, uncertain omitted for univariate correlations and imputed only on training folds for Ridge",
            "rank": "descending midrank within main or ICLR 2025 native PDF; missing results excluded",
            "partial": "canary-only submissions are excluded from full-cohort inference",
        },
    }
    checks = {}
    diag = {}
    records = blanks()
    for p in papers:
        k = p["blind_id"]
        packet = read(bound_file(OLD, "packets/" + k + ".json", p["packet_sha256"]))
        for a in ARMS:
            for rep in ("r1", "r2") if p["stability"] else ("r1",):
                cid = k + "-" + a + "-" + rep
                if cid not in b["per_request"]:
                    continue
                v = checked(cid, manifest[cid], packet, cards[k])
                checks[cid] = {
                    "state": v["state"],
                    "ordered": v["order_ok"],
                    "transport": v["transport"],
                }
                if v["diag"] is not None:
                    diag[cid] = v["diag"]
                if v["state"] == "scored":
                    records[a][rep][k] = v["result"]
    save("audit/citations.json", diag)
    ev["status_per_request"] = checks
    ev["citation_audit_all_rounds"] = {
        arm: base.citations_summary(
            [details for cid, details in diag.items() if manifest[cid]["arm"] == arm]
        )
        for arm in ARMS
    }
    for label, empty in (("zero", True), ("with_cards", False)):
        keys = [k for k, items in cards.items() if (not items) == empty]
        observed = [checks[cid]["state"] for k in keys if (cid := k + "-D2-r1") in checks]
        ev.setdefault("d2_card_strata_r1", {})[label] = {
            "planned": len(keys),
            "submitted": len(observed),
            "states": dict(Counter(observed)),
            "external_comparisons": sum(
                len(records["D2"]["r1"][k]["prior_comparisons"])
                for k in keys
                if k in records["D2"]["r1"]
            ),
        }
    for a in ARMS:
        s = [r for k, r in checks.items() if "-" + a + "-" in k]
        unique_papers = {k.split("-")[0] for k in b["per_request"] if "-" + a + "-" in k}
        b["by_arm"][a].update(
            semantic=dict(Counter(v["state"] for v in s)),
            recognized=sum(v["state"] == "recognized" for v in s),
            incomplete=sum(v["transport"] == "incomplete" for v in s),
            raw_order_errors=sum(v["transport"] == "completed" and not v["ordered"] for v in s),
            completion_rate=sum(v["transport"] == "completed" for v in s) / len(s) if s else None,
            unique_papers=len(unique_papers),
            mean_cost_per_unique_paper_including_reruns=float(
                D(b["by_arm"][a]["usd"]) / len(unique_papers)
            )
            if unique_papers
            else None,
        )
    save("billing-reconciliation.json", b)
    if not canary["pass"] and b["submitted"] in (10, 12):
        ev["status"] = "stopped_at_canary"
        previous(papers, records)
        old_scores = {}
        ev["historical_controls_only"] = {}
        for group in COHORTS:
            carrier = "pdf" if group == "iclr2025_pdf" else group
            cohort = [p for p in papers if p["cohort"] == carrier]
            g = [p for p in cohort if group != "iclr2025_pdf" or p["edition"] == "ICLR-2025"]
            ev["historical_controls_only"][group] = {}
            for arm in OLD_ARMS:
                if (carrier, arm) not in old_scores:
                    old_scores[carrier, arm] = met.score_maps(cohort, records[arm])[0]["r1"]
                ev["historical_controls_only"][group][arm] = {
                    m: met.single(g, method_map(old_scores[carrier, arm], m)) for m in met.METHODS
                }
        ev["canary_readings"] = {
            a: {
                k: {
                    "equal": mean(met.features(v)),
                    "dual_track_60_40": met.dual(v),
                    "direct": v["overall"],
                    "major_findings": {
                        ax: {"finding": w["finding"], "block": w["evidence"]["block_id"]}
                        for ax, w in v["risks"].items()
                        if w["level"] == "major"
                    },
                }
                for k, v in records[a]["r1"].items()
            }
            for a in ARMS
        }
        ev["case_status_before_release"] = []
        for prefix in archive_selections()["comparison_cases"]:
            p = next(p for p in papers if p["blind_id"].startswith(prefix))
            k = p["blind_id"]
            keys = {
                q["blind_id"]
                for q in papers
                if q["cohort"] == p["cohort"] and q["edition"] == p["edition"]
            }
            row = {
                "blind_id": k,
                "edition": p["edition"],
                "tier": p["tier"],
                "historical": {},
                "canary": {},
            }
            for a in OLD_ARMS:
                v = subset(method_map(old_scores[p["cohort"], a], "equal"), keys)
                row["historical"][a] = {"equal": v.get(k), "rank": rank_of(v, k), "n": len(v)}
            for a in ARMS:
                item = ev["canary_readings"][a].get(k)
                row["canary"][a] = {
                    "equal": item["equal"] if item else None,
                    "state": checks.get(k + "-" + a + "-r1", {}).get("state", "not_submitted"),
                }
            ev["case_status_before_release"].append(row)
        save("evaluation.json", ev)
        render(ev, b, dry)
        return
    if b["submitted"] != 314:
        raise ValueError("incomplete submissions; await terminal batches")
    legacy = previous(papers, records)
    maps = {}
    fitlog = {}
    groups = {
        "main": [p for p in papers if p["cohort"] == "main"],
        "pdf": [p for p in papers if p["cohort"] == "pdf"],
        "iclr2025_pdf": [p for p in papers if p["cohort"] == "pdf" and p["edition"] == "ICLR-2025"],
    }
    for name in ("main", "pdf"):
        g = groups[name]
        maps[name] = {}
        fitlog[name] = {}
        for a in records:
            scores, fitlog[name][a] = met.score_maps(g, records[a])
            maps[name][a] = scores
            if a in OLD_ARMS:
                for rep in ("r1", "r2"):
                    history_scores = legacy[name]["arms"][a]["scores_" + rep]
                    if set(history_scores) != set(scores[rep]) or any(
                        not isclose(v, scores[rep][k][m], abs_tol=1e-9)
                        for k, vals in history_scores.items()
                        for m, v in vals.items()
                    ):
                        raise ValueError("historical metric replay disagrees")
    maps["iclr2025_pdf"] = {
        a: {r: subset(v, {p["blind_id"] for p in groups["iclr2025_pdf"]}) for r, v in z.items()}
        for a, z in maps["pdf"].items()
    }
    save("audit/folds.json", fitlog)
    save("paper-scores.json", maps)
    for name, g in groups.items():
        keys = {p["blind_id"] for p in g}
        out = {
            "n": len(g),
            "human": st.human_baseline(g)["pooled_within_edition"]
            | {"single_reviewer_auc": base.single_auc(g)["pooled_within_edition"]},
            "scores": {},
            "paired": {},
            "calibration": {},
            "paired_calibration_to_B": {
                a: met.paired_calibration(g, records["B"]["r1"], records[a]["r1"]) for a in ARMS
            },
            "citation_audit": {},
            "stability": {},
            "strict": {},
        }
        ev["cohorts"][name] = out
        for a in records:
            data = maps[name][a]
            out["scores"][a] = {m: met.single(g, method_map(data["r1"], m)) for m in met.METHODS}
            out["calibration"][a] = met.calibration(g, records[a]["r1"])
            if a not in ARMS:
                continue
            out["citation_audit"][a] = {
                rep: base.citations_summary(
                    [diag[cid] for k in keys if (cid := k + "-" + a + "-" + rep) in diag]
                )
                for rep in ("r1", "r2")
            }
            strict = {k for k in keys if diag.get(k + "-" + a + "-r1", {}).get("strict")}
            out["strict"][a] = {
                m: met.single(g, subset(method_map(data["r1"], m), strict)) for m in met.METHODS
            }
            if name == "main":
                out["stability"][a] = {}
                for m in met.METHODS:
                    first = method_map(data["r1"], m)
                    second = method_map(data["r2"], m)
                    avg = {k: (first[k] + second[k]) / 2 for k in first.keys() & second.keys()}
                    target = [p for p in g if p["stability"]]
                    out["stability"][a][m] = base.stability(g, first, second) | {
                        "k1": met.single(target, subset(first, avg)),
                        "k2": met.single(target, avg),
                        "gain": met.contrast(target, first, avg),
                    }
        for ref, new in PAIRS:
            out["paired"][new + "−" + ref] = {
                m: met.contrast(
                    g, method_map(maps[name][ref]["r1"], m), method_map(maps[name][new]["r1"], m)
                )
                for m in met.METHODS
            }
    ev["transfer"] = {
        a: {
            ("plus_risks" if risk else "seven_dims") + "_" + str(alpha): met.transfer(
                groups["main"], groups["iclr2025_pdf"], records[a]["r1"], alpha, risk
            )
            for risk in (False, True)
            for alpha in (1, 20)
        }
        for a in ARMS
    }
    ev["cases"] = []
    for prefix in archive_selections()["comparison_cases"]:
        p = next(p for p in papers if p["blind_id"].startswith(prefix))
        k = p["blind_id"]
        group = "main" if p["cohort"] == "main" else "iclr2025_pdf"
        m = {a: method_map(maps[group][a]["r1"], "equal") for a in records}
        common = set.intersection(*(set(v) for v in m.values()))
        cr = {
            "blind_id": k,
            "cohort": group,
            "tier": p["tier"],
            "human_mean": mean(p["ratings"]),
            "cards": len(cards[k]),
            "reads": {},
        }
        for a in records:
            rec = records[a]["r1"].get(k)
            cr["reads"][a] = {
                "scores": maps[group][a]["r1"].get(k),
                "rank": rank_of(m[a], k),
                "n": len(m[a]),
                "common_rank": rank_of(subset(m[a], common), k),
                "common_n": len(common),
                "major_axes": [ax for ax in AXES if rec["risks"][ax]["level"] == "major"]
                if rec
                else None,
                "comparisons": [
                    {
                        "id": x["prior_work_id"],
                        "anchor": x["evidence"]["block_id"],
                        "comparison": x["comparison"],
                    }
                    for x in rec.get("prior_comparisons", [])
                ]
                if rec
                else [],
                "originality_anchor": rec["dimensions"]["originality"]["evidence"]["block_id"]
                if rec
                else None,
            }
        cr["paired_changes"] = {}
        for ref, new in PAIRS:
            common_pair = set(m[ref]) & set(m[new])
            if k not in common_pair:
                cr["paired_changes"][new + "−" + ref] = {
                    "n": len(common_pair),
                    "equal_delta": None,
                    "rank_gain": None,
                }
                continue
            cr["paired_changes"][new + "−" + ref] = {
                "n": len(common_pair),
                "equal_delta": m[new][k] - m[ref][k],
                "rank_gain": rank_of(subset(m[ref], common_pair), k)
                - rank_of(subset(m[new], common_pair), k),
            }
        ev["cases"].append(cr)
    save("evaluation.json", ev)
    render(ev, b, dry)
    print("evaluation complete", ev["status"], b["actual_usd"], flush=True)


def verify():
    from .review_dispatch import budget

    roster_, cards = roster()
    ev = read(output("evaluation.json"))
    billing = read(output("billing-reconciliation.json"))
    summ = read(output("summary.json"))
    dry = read(output("dry-run.json"))
    pre = budget()
    b = bill(read(output("request-manifest.json")), dry, pre)
    if b["actual_usd"] != billing["actual_usd"] or b["submitted"] != summ["submitted"]:
        raise ValueError("billing replay")
    rates = {k: D(v) for k, v in billing["usd_per_million_tokens_for_this_run"].items()}
    if billing["long_context_requests"]:
        raise ValueError("unplanned tariff")
    for arm in ARMS:
        counts = billing["by_arm"][arm]["token_totals"]
        cached = counts["cached_read_tokens"]
        writes = counts["cache_write_tokens"]
        uncached = counts["input_tokens"] - cached - writes
        by_token_class = (
            uncached * rates["standard_input"]
            + cached * rates["cached_read"]
            + writes * rates["cache_write"]
            + counts["output_tokens"] * rates["output_including_reasoning"]
        ) / 1_000_000
        if by_token_class != D(b["by_arm"][arm]["usd"]):
            raise ValueError("aggregate bill differs from receipt sum")
    checked = 0
    if ev["status"] != "stopped_at_canary":
        maps = read(output("paper-scores.json"))
        for cohort in ("main", "iclr2025_pdf"):
            g = (
                [p for p in roster_ if p["cohort"] == "main"]
                if cohort == "main"
                else [p for p in roster_ if p["cohort"] == "pdf" and p["edition"] == "ICLR-2025"]
            )
            for a in (*OLD_ARMS, *ARMS):
                for m in met.METHODS:
                    v = method_map(maps[cohort][a]["r1"], m)
                    gp = [p for p in g if p["blind_id"] in v]
                    if len(gp) < 3 or len(set(v.values())) < 2:
                        continue
                    target = [mean(p["bound_scores"]) for p in gp]
                    s = [v[p["blind_id"]] for p in gp]
                    expected = correlation(s, target, method="ranked")
                    recorded = ev["cohorts"][cohort]["scores"][a][m]
                    positive = [v[p["blind_id"]] for p in gp if p["tier"] != "Reject"]
                    negative = [v[p["blind_id"]] for p in gp if p["tier"] == "Reject"]
                    high = [v[p["blind_id"]] for p in gp if p["tier"] in {"Oral", "Spotlight"}]
                    posters = [v[p["blind_id"]] for p in gp if p["tier"] == "Poster"]
                    # Give each paper the same number of copies and each of its reviewers equal weight.
                    copies = lcm(*(len(p["bound_scores"]) for p in gp))
                    predictions, votes = [], []
                    for p, x in zip(gp, s):
                        predictions.extend([x] * copies)
                        votes.extend(p["bound_scores"] * (copies // len(p["bound_scores"])))
                    expected_metrics = {
                        "rho_mean": expected,
                        "rho_one": correlation(predictions, votes, method="ranked"),
                        "auc": pairwise_auc(positive, negative),
                        "high_auc": pairwise_auc(high, posters),
                    }
                    for metric, value in expected_metrics.items():
                        got = recorded[metric]["value"]
                        if (got is None) != (value is None) or (
                            got is not None and not isclose(value, got, abs_tol=1e-10)
                        ):
                            raise ValueError(f"independent {cohort}/{a}/{m}/{metric} verification")
                    checked += 1
    save(
        "closeout.json",
        {
            "passed": True,
            "status": ev["status"],
            "independent_single_edition_score_checks": checked,
            "metrics_per_score_check": ["rho_mean", "rho_one", "auc", "high_auc"],
            "reconciled_submissions": b["submitted"],
            "usd": b["actual_usd"],
            "files": {
                f: digest(output(f))
                for f in (
                    "report.md",
                    "summary.json",
                    "evaluation.json",
                    "billing-reconciliation.json",
                    "tests.log",
                    "preflight.json",
                    "claims-bindings.json",
                )
            },
        },
    )
    print("verified", b["submitted"], b["actual_usd"], checked, flush=True)


def pairwise_auc(positives, negatives):
    if not positives or not negatives:
        return None
    return mean(int(i > j) + 0.5 * int(i == j) for i in positives for j in negatives)
