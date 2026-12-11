from collections import Counter
from copy import deepcopy
from decimal import Decimal
from math import sqrt

import numpy as np
import pytest

from publication_review import batch
from publication_review.reader import request_for
from publication_review.storage import dump

from . import analysis, materials, runner
from .checklist import (
    FLOOR_ITEMS,
    ITEMS,
    SCHEMA,
    VALIDATOR,
    exclude_reused,
    request,
    score,
    validate,
)
from .materials import QUOTAS, read, select, stratum


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("离线测试访问网络")

    monkeypatch.setattr(batch, "request", forbidden)


def answer():
    return {
        "recognized": False,
        "unusable": False,
        "exclusion_reason_zh": "",
        "paper_type": "theory",
        "main_claim_zh": "在给定条件下结论成立。",
        "scope_qualifiers": [
            {"excerpt_ids": ["I0001"], "qualifier_zh": "仅限给定条件。"}
        ],
        "items": {
            k: {"met": False, "excerpt_ids": [], "reason_zh": "未报告直接结果。"}
            for k in ITEMS
        },
    }


def raw(key, result):
    return {
        "fingerprint": key,
        "response_id": "response-" + key,
        "route": "Batch",
        "model": batch.MODEL,
        "status": "completed",
        "answer": result,
        "usage": {
            "input_tokens": 200,
            "output_tokens": 80,
            "cached_input_tokens": 0,
            "cache_write_tokens": 0,
        },
    }


def validate_answer(a, blocks=None):
    paper = {"blocks": blocks or {"I0001": "We work under this assumption."}}
    slot = {"custom_id": "key", "corpus": "screen", "paper_id": "p", "round": "r1"}
    return validate(paper, slot, raw("key", a))


def test_source_wire_scope_and_strict_schema():
    b = {"I0001": "Only the stated method.", "I0002": "A measured comparison."}
    row = request(b, "r1")
    assert (
        row["body"]["input"][-1]
        == request_for("v1", {"introduction": b})["body"]["input"][-1]
    )
    assert request(b, "r2")["body"] == row["body"]
    assert (
        row["body"]["reasoning"] == {"effort": "medium"}
        and row["body"]["max_output_tokens"] == 5000
    )
    assert len(ITEMS) == 16 and len(FLOOR_ITEMS) == 8
    assert list(SCHEMA["properties"]).index("scope_qualifiers") < list(
        SCHEMA["properties"]
    ).index("items")
    a = answer()
    assert VALIDATOR.is_valid(a)
    a["total"] = 16
    assert not VALIDATOR.is_valid(a)
    del a["total"]
    a["items"]["M_S1"]["met"] = True
    assert not VALIDATOR.is_valid(a)
    assert validate_answer(a)["status"] == "citation_or_schema_fail"


def test_all_citations_verified_even_on_negative_items_and_qualifiers():
    a = answer()
    a["items"]["A_B1"].update(met=True, excerpt_ids=["I0001"])
    a["items"]["A_S1"]["excerpt_ids"] = ["I0001"]
    assert validate_answer(a)["status"] == "valid"
    a["scope_qualifiers"][0]["excerpt_ids"] = ["I0002"]
    assert validate_answer(a)["status"] == "citation_or_schema_fail"
    assert validate_answer(a, {"I0001": "One result.", "I0002": "See [URL]."})[
        "redaction"
    ]
    a["scope_qualifiers"][0]["excerpt_ids"] = ["I0001"]
    a["items"]["A_S1"]["excerpt_ids"] = ["I0001", "I0001"]
    assert validate_answer(a)["status"] == "citation_or_schema_fail"
    a["items"]["A_S1"]["excerpt_ids"] = []
    assert (
        validate_answer(a, {"I0001": "same", "I0002": "same"})["status"]
        == "citation_or_schema_fail"
    )
    a["recognized"] = True
    a["exclusion_reason_zh"] = "认出论文。"
    assert validate_answer(a)["status"] == "recognized"


def test_deterministic_scores_and_two_floors():
    flags = dict.fromkeys(ITEMS, True)
    assert score(flags)["dims"] == [4] * 4
    flags["A_B1"] = False
    got = score(flags)
    assert (got["floor_score"], got["strength_score"], got["total"]) == (7, 8, 15)
    assert got["floor_pass"] == {"all_8": False, "at_least_7_and_support": True}
    flags["A_B1"], flags["S_B2"] = True, False
    assert not any(score(flags)["floor_pass"].values())
    assert score(dict.fromkeys(ITEMS, False))["total"] == 0


def test_duplicate_responses_invalidate_both_and_retain_charges():
    a = validate_answer(answer())
    result = {"r1": deepcopy(a), "r2": deepcopy(a)}
    exclude_reused(result)
    assert all(
        r["status"] == "api_error" and "total" not in r and r["billing"]["usd"]
        for r in result.values()
    )


def population():
    p = []
    for corpus, quotas in QUOTAS.items():
        for (edition, group), n in quotas.items():
            for i in range(n + 3):
                p.append(
                    {
                        "corpus": corpus,
                        "id": f"{edition}-{group}-{i}",
                        "edition": edition,
                        "tier": "Poster" if group == "Accept" else group,
                        "type": ("method", "theory", "empirical", "resource")[i % 4],
                        "carrier": ("txt", "pdf")[i % 2],
                        "redaction_ids": [],
                    }
                )
    return p


def test_seed_and_quota_ignore_scores_and_redaction():
    p = population()
    selected = select(p)
    before = [x["id"] for x in selected]
    for i, r in enumerate(p):
        r.update(total=i, redaction_ids=["I0001"])
    assert [q["id"] for q in select(p[::-1])] == before
    assert Counter(stratum(r) for r in selected) == {
        k: v for q in QUOTAS.values() for k, v in q.items()
    }


def test_fingerprint_failure_stops_before_transport(tmp_path):
    dump(tmp_path / "request_plan.json", {"study_id": "old"})
    dump(tmp_path / "results.lock.json", {"study_id": "old", "papers_sha256": "wrong"})
    dump(tmp_path / "papers.json", [])
    with pytest.raises(ValueError, match="指纹"):
        materials.load_materials(tmp_path)


def test_joint_budget_boundary_and_idempotent_reservation(tmp_path):
    p = {
        "study_id": "s",
        "slots": [{"batch": b, "reserve_usd": "5"} for b in ("v2-r1", "v2-r2")],
    }
    g = {b: [{"custom_id": b}] for b in ("v2-r1", "v2-r2")}
    dump(tmp_path / "budget.json", {"study_id": "s", "cap_usd": "10", "groups": {}})
    p["slots"][0]["reserve_usd"] = "5.01"
    with pytest.raises(ValueError, match="超过"):
        runner.reserve_all(tmp_path, p, g)
    assert not read(tmp_path / "budget.json")["groups"]
    p["slots"][0]["reserve_usd"] = "5"
    runner.reserve_all(tmp_path, p, g)
    runner.reserve_all(tmp_path, p, g)
    assert (
        sum(
            Decimal(v["committed_usd"])
            for v in read(tmp_path / "budget.json")["groups"].values()
        )
        == 10
    )


def test_pair_level_sem_icc_auc_ties_and_missing_bounds():
    papers = [
        {"corpus": "screen", "edition": "ICLR-2023", "tier": t}
        for t in ("Reject", "Reject", "Poster", "Poster")
    ]
    panel = analysis.Panel(papers, 100)
    pool = analysis.Comparisons(panel, "screen")
    auc, _ = pool.auc(np.array([1, 2, 2, np.nan]))
    assert (auc["registered_pairs"], auc["valid_pairs"]) == (4, 2)
    assert auc["auc"]["estimate"] == 0.75 and auc["ties"]["estimate"] == 0.5
    assert auc["auc"]["missing_bounds"] == [0.375, 0.875]
    scores = np.zeros((4, 2, 5))
    scores[:, :, 0] = [[1, 3], [4, 4], [0, 0], [np.nan, np.nan]]
    scores[3, :, :] = np.nan
    st, _ = analysis.stability(panel, scores, {"floor": scores[:, :, 0]})
    assert st["total/SEM"]["estimate"] == pytest.approx(sqrt(2 / 3))
    assert st["ICC"]["estimate"] == pytest.approx((8 - 2 / 3) / (8 + 2 / 3))
    assert st["total/MPAD"]["missing_bounds"] == [0.5, 4.5]
    assert st["total/SEM"]["bootstrap_valid"] > 0


def test_full_paired_analysis_on_representative_missing_and_scores():
    papers = select(population())
    base, v2 = {}, {}
    for i, p in enumerate(papers):
        for j, rnd in enumerate(("r1", "r2")):
            key = (p["corpus"], p["id"], rnd)
            flags = {k: (i + t + j) % 3 != 0 for t, k in enumerate(ITEMS)}
            rec = validate_answer(answer())
            rec.update(score(flags))
            v2[key] = deepcopy(rec)
            base[key] = deepcopy(rec)
            if i == 0 and j == 1:
                v2[key].update(status="citation_or_schema_fail", redaction=True)
    s = analysis.compute(papers, base, v2, draws=70)
    assert s["paired_four_valid"] == 59
    assert s["missing_and_cost"]["V2"]["redaction_slots"] == 1
    assert s["item_diagnostics"]["S_B2"]["papers_both"] == 59
    assert (
        s["by_corpus"]["screen"]["pairs_registered"] == 272
        and s["by_corpus"]["ccf_dev"]["pairs_registered"] == 150
    )
    assert s["external"]["screen"]["total"]["mean"]["auc_minus_v1"]["estimate"] == 0
    choice = {"auc_rule": "point", "floor_rule": "at_least_7_and_support"}
    assert analysis.gate_decisions(s, choice)["checks"]["c_accept_reject"] == "Pass"
    s["external"]["screen"]["total"]["mean"]["auc_minus_v1"]["ci95"] = [-0.1, 0.1]
    assert (
        analysis.gate_decisions(s, dict(choice, auc_rule="ci_zero"))["checks"][
            "c_accept_reject"
        ]
        == "Iterate"
    )


def test_two_independent_batches_to_report_and_resume(tmp_path, monkeypatch):
    papers = select(population())
    baseline = {}
    for i, p in enumerate(papers):
        p["blocks"] = {"I0001": f"Result under condition {i}."}
        p["text_sha256"] = str(i)
        for rnd in ("r1", "r2"):
            r = validate_answer(answer())
            baseline[f"{p['corpus']}/{p['id']}/{rnd}"] = r
    monkeypatch.setattr(
        runner, "load_materials", lambda: (papers, baseline, {"study_id": "fixture"})
    )
    source = tmp_path / "prior"
    token = source / "tokenizer" / runner.VOCAB_FILE
    token.parent.mkdir(parents=True)
    token.write_bytes(b"fixture vocabulary")
    monkeypatch.setattr(runner, "SOURCE", source)
    monkeypatch.setattr(runner, "VOCAB_SHA", runner.digest(token.read_bytes()))
    monkeypatch.setattr(
        runner,
        "price",
        lambda *args: {
            "estimated_input_tokens": 500,
            "estimated_usd": ".0065",
            "reserve_usd": ".04",
        },
    )
    compute = analysis.compute
    monkeypatch.setattr(
        analysis, "compute", lambda papers, v1, v2: compute(papers, v1, v2, draws=64)
    )
    batches = []

    def offline_batch(rows, cache):
        batches.append(cache.name)
        return {r["custom_id"]: raw(r["custom_id"], answer()) for r in rows}

    monkeypatch.setattr(batch, "run", offline_batch)
    work = tmp_path / "pilot"
    runner.preflight(work)
    assert not batches and not read(work / "budget.json")["groups"]
    result = runner.execute(work)
    assert sorted(batches) == ["v2-r1", "v2-r2"]
    assert result["execution"]["distinct_response_ids"] == 120
    assert result["decision"]["overall"] == "Iterate"
    original = (work / "report.md").read_bytes()
    runner.execute(work)
    assert (work / "report.md").read_bytes() == original and len(batches) == 2
