"""Independent checks against the original service responses and paper-level rank calculations."""

from decimal import Decimal
from math import isclose
from statistics import mean
from scipy.stats import spearmanr
from .common import RUN, OUT as ARCHIVE, read, write
from .run_files import COHORT_SHA, CARDS_SHA, ARCHIVED_MANIFEST, AUDIT_SHA
from ..data import digest


def closeout(evaluation, bill):
    root = RUN / "receipts"
    manifest = read(RUN / "request-manifest.json")
    roster = read(RUN / "cohorts.lock.json")["papers"]
    ledger = read(root / "budget-ledger.json")
    assert set(ledger) == set(manifest) and len(manifest) == 902
    for path, fp in (("cohorts.lock.json", COHORT_SHA), ("cards.json", CARDS_SHA)):
        assert digest(ARCHIVE / path) == digest(RUN / path) == fp
    original = {
        "summary.json": "7398805928a96b373e11a3414e3c8dfcb2cef88d1e72f77a8ce6dd7abecbd77b",
        "request-manifest.json": ARCHIVED_MANIFEST,
        "audit/retrieval.json": AUDIT_SHA,
    }
    assert all(digest(ARCHIVE / path) == fp for path, fp in original.items())
    total = Decimal()
    seen = set()
    jobs = set()
    responses = set()
    for statefile in (root / "transport").glob("*/state.json"):
        job = read(statefile)
        tag = job["job_id"]
        assert tag not in jobs
        assert statefile.parent.name == job["input_sha"] and job["status"] == "completed"
        jobs.add(tag)
        lines = []
        for field in ("output", "errors"):
            if job.get(field):
                lines.extend(read(statefile.with_name(field + ".json")))
        assert len(lines) == job["counts"]["total"]
        for r in lines:
            k = r["custom_id"]
            assert k in manifest and k not in seen
            seen.add(k)
            v = bill["per_request"][k]
            assert v["job_id"] == tag
            raw = (r.get("response") or {}).get("body") or {}
            u = raw.get("usage")
            if not u:
                continue
            assert raw["id"] not in responses and raw["model"] == "gpt-6.2-sol"
            responses.add(raw["id"])
            i, o = u["input_tokens"], u["output_tokens"]
            h = u["input_tokens_details"]
            c = h["cached_tokens"]
            w = h.get("cache_write_tokens", 0)
            rate = tuple(
                map(Decimal, ("2", ".10", "2.50", "7.50") if i > 272000 else ("1", ".05", "1.25", "5"))
            )
            usd = ((i - c - w) * rate[0] + c * rate[1] + w * rate[2] + o * rate[3]) / 1_000_000
            assert usd == Decimal(v["usd"]) == Decimal(ledger[k]["spent"])
            assert usd <= Decimal(ledger[k]["reserved"]) and o <= manifest[k]["max_output_tokens"]
            total += usd
    assert (
        len(seen) == bill["confirmed_submitted"]
        and total == Decimal(bill["usd_from_provider_usage"]) < 65
    )
    assert set(manifest) - seen == {
        k for k, v in bill["per_request"].items() if v["transport"] == "dependency_abstained"
    }
    checked = 0
    for cohort in ("main", "pdf"):
        group = [p for p in roster if p["cohort"] == cohort]
        for a, arm in evaluation[cohort]["arms"].items():
            for f, m in arm["methods"].items():
                for ed, row in m["metrics"]["editions"].items():
                    subset = [
                        p
                        for p in group
                        if p["edition"] == ed and f in arm["scores_r1"].get(p["blind_id"], {})
                    ]
                    values = [arm["scores_r1"][p["blind_id"]][f] for p in subset]
                    target = [mean(p["bound_scores"]) for p in subset]
                    scores = row["arms"][f]
                    assert len(values) == row["n"]
                    if len(values) >= 3 and len(set(values)) > 1 and len(set(target)) > 1:
                        assert isclose(
                            float(spearmanr(values, target).statistic),
                            scores["rho_mean"]["value"],
                            abs_tol=1e-10,
                        )
                        checked += 1
                    pos = [v for v, p in zip(values, subset) if p["tier"] != "Reject"]
                    neg = [v for v, p in zip(values, subset) if p["tier"] == "Reject"]
                    if pos and neg:
                        auc = mean((1 if x > y else 0.5 if x == y else 0) for x in pos for y in neg)
                        assert isclose(auc, scores["auc"]["value"], abs_tol=1e-10)
                        checked += 1
                if "stability" in m:
                    s = m["stability"]
                    pairs = s["per_paper"]
                    assert sum(abs(v["r2"] - v["r1"]) >= 1 for v in pairs) == s["jump_ge_1"]["count"]
            for folds in arm["folds"].values():
                for fold in folds.values():
                    assert not set(fold["train_ids"]) & set(fold["held_out_ids"])
    result = {
        "passed": True,
        "actual_usd_from_original_service_usage": str(total),
        "provider_jobs": len(jobs),
        "unique_submitted_ids": len(seen),
        "unique_billed_response_ids": len(responses),
        "independent_edition_rank_or_auc_checks": checked,
        "cohort_sha256": COHORT_SHA,
        "cards_sha256": CARDS_SHA,
        "stage1a_unchanged": True,
    }
    write(RUN / "audit/closeout.json", result)
    return result
