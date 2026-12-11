"""Stage 1B gate, evidence and held-out calibration regression tests (no transport)."""

import copy
import math
import tempfile
from pathlib import Path
import pytest
from .test_stage1 import PKT, EVID, CARD, answer
from . import test_stage1 as fixtures
from .stage1 import dispatch as disp
from .stage1.common import RUN, write
from .stage1.protocol import body_ids, check_answer, citation_diagnostics, quote_valid, AXES
from .stage1.evaluation import stability, oof, full_auc_bounds, extract_reads, citations_summary
from .stage1.experiment import CAPS


def block(i, t, kind="paragraph"):
    return {"id": f"B{i:04}", "kind": kind, "text": t, "figures": []}


@pytest.mark.parametrize(
    "title,kind",
    [
        ("Appendix", "heading"),
        ("Supplementary Material", "paragraph"),
        ("A\nIMPLEMENTATION", "paragraph"),
        ("A. Additional experiments", "heading"),
        ("A Proof of the upper bound", "paragraph"),
        ("Appendix B Full derivation", "heading"),
        ("7 Proofs", "heading"),
    ],
)
def test_reopen_after_reference_boundary(title, kind):
    pkt = copy.deepcopy(PKT)
    pkt["blocks"] += [
        block(7, "A. Smith, B. Hall. Learning from noise. 2012."),
        block(8, title, kind),
        block(9, "These appendix observations reproduce the result."),
    ]
    items = body_ids(pkt["blocks"])
    assert "B0006" not in items and "B0007" not in items and "B0009" in items
    a = answer("A")
    a["result"]["dimensions"]["clarity"]["evidence"] = {
        "block_id": "B0009",
        "quote": "appendix observations",
    }
    diag = citation_diagnostics("A", a, pkt, [])
    assert diag["strict"] and any(q["location"] == "appendix" for q in diag["quotes"])


def test_mixed_block_and_incidental_letter_a():
    b = [
        block(1, "1 Introduction", "heading"),
        block(2, "2 Method\na result\nA\ndataset with errors"),
        block(3, "References\nA. Smith, 2001.\nA\nPROOF\nDerived here."),
    ]
    parts = body_ids(b)
    assert "Derived here." in parts["B0003"] and "Smith" not in parts["B0003"]
    a = answer("A")
    a["result"]["dimensions"]["clarity"]["evidence"] = {
        "block_id": "B0002",
        "quote": "dataset with errors",
    }
    assert (
        next(
            q["location"]
            for q in citation_diagnostics("A", a, {"blocks": b}, [])["quotes"]
            if q["field"] == "dimension.clarity"
        )
        == "main"
    )


def test_repeated_quote_across_blocks_and_overlaps_within():
    assert quote_valid({"b": "xxx", "c": "xxx"}, {"block_id": "c", "quote": "xxx"})
    assert not quote_valid({"b": "xxx"}, {"block_id": "b", "quote": "xx"})
    a = answer("D")
    a["result"]["prior_comparisons"][0]["prior_work_id"] = "not-frozen"
    assert check_answer("D", a, PKT, [CARD]) == "foreign_prior_work_id"
    assert (
        citations_summary([citation_diagnostics("D", a, PKT, [CARD])])["prior_ids_legal"]["fraction"] == 0
    )
    a = answer("C")
    a["result"]["prior_comparisons"][0]["comparison"] = " "
    assert check_answer("C", a, PKT, [CARD]) == "empty_judgment"


def test_jump_rates_and_sem_single_reading():
    g = [{"blind_id": str(i), "tier": "Poster", "stability": True} for i in range(4)]
    first = dict.fromkeys(("0", "1", "2"), 5)
    second = {"0": 5, "1": 5.5, "2": 6}
    a = stability(g, first, second)
    assert a["paired"] == 3 and a["target"] == 4 and a["jump_ge_1"]["fraction"] == 1 / 3
    assert (
        a["jump_ge_0_5"]["fraction"] == 2 / 3
        and a["jump_ge_1"]["wilson95"][0] < 1 / 3 < a["jump_ge_1"]["wilson95"][1]
    )
    assert a["SEM"] == pytest.approx(math.sqrt(1.25 / 6)) and a["halfwidth95"] == pytest.approx(
        1.96 * a["SEM"]
    )


def test_train_only_risk_imputation_and_calibration():
    import numpy as np

    group = fixtures.Design().group()
    answers = {}
    for i, p in enumerate(group):
        rec = answer("B")["result"]
        for j, axis in enumerate(AXES):
            rec["risks"][axis]["level"] = ("none", "minor", "major", "uncertain")[(i + j) % 4]
        answers[p["blind_id"] + "-B-r1"] = rec
    raw, _, folds = extract_reads(group, "B", answers)
    f = folds["oof_ridge_plus_risks"]["0"]
    assert len(f["imputation"]) == 11 and not set(f["held_out_ids"]) & set(f["train_ids"])
    key = f["held_out_ids"][0]
    old = raw["r1"][key]["oof_ridge_plus_risks"]
    edited = [p | {"ratings": [900, 900]} if p["blind_id"] in f["held_out_ids"] else p for p in group]
    raw2, _, folds2 = extract_reads(edited, "B", answers)
    assert raw2["r1"][key]["oof_ridge_plus_risks"] == old and f == folds2["oof_ridge_plus_risks"]["0"]
    for p in group:
        answers[p["blind_id"] + "-B-r1"]["risks"]["rigor"]["level"] = "uncertain"
    _, _, spec = extract_reads(group, "B", answers)
    assert all(np.isfinite(v) for f in spec["oof_ridge_plus_risks"].values() for v in f["imputation"])


def test_canary_fixed_draw_and_abnormal_union():
    papers = [{"blind_id": str(i), "cohort": "main" if i < 8 else "pdf"} for i in range(10)]
    bindings = {p["blind_id"] + "-" + a + "-r1": True for p in papers for a in "ABCD"}
    ordered = disp.canary_order(papers)
    del bindings[ordered[0] + "-B-r1"]
    ids = disp.select_canary(ordered, bindings)
    assert len(set(ids)) == 20 and {i.split("-")[0] for i in ids} == set(ordered[1:6])
    with tempfile.TemporaryDirectory(dir=RUN) as tmp:
        d = Path(tmp)
        m = {}
        cards = {}
        for cid in ids:
            k, a, _ = cid.split("-")
            m[cid] = {"blind_id": k, "arm": a}
            cards[k] = [CARD]
            write(d / (cid + ".json"), {"status": "completed", "answer": answer(a)})
        for i, state in enumerate(("incomplete", "provider_failure", "invalid_answer")):
            write(d / (ids[i] + ".json"), {"status": state})
            result = disp.canary_gate(ids, d, m, cards)
            assert result["abnormal"] == i + 1 and result["pass"] == (i < 2)


def test_chunks_and_caps():
    assert CAPS == {"claims": 1280, "V1": 4096, "A": 4608, "B": 5632, "C": 5120, "D": 6144}
    data = {"a": {"bytes": 90_000_000}, "b": {"bytes": 50_000_000}, "c": {"bytes": 70_000_000}}
    assert list(disp.chunks(data, data)) == [["a", "b"], ["c"]]
    with pytest.raises(ValueError):
        list(disp.chunks(["a"], {"a": {"bytes": 140_000_001}}))


def test_v1_verifier_uses_exact_submitted_excerpt_ids():
    import json
    from .stage1.evaluation import v1_source

    def row(text):
        return {"body": {"input": [{}, {"content": json.dumps({"introduction": text})}]}}

    assert (
        v1_source(row("[1] One result.\n[2] A second observation."))
        == "One result.\n\nA second observation."
    )
    with pytest.raises(ValueError):
        v1_source(row("[1] One result.\n[3] A second observation."))


def test_auc_bound_counts_only_within_edition_pairs():
    g = [
        dict(blind_id=str(i), tier=("Poster", "Reject")[i % 2], edition="X" if i < 3 else "Y")
        for i in range(4)
    ]
    assert full_auc_bounds(g, {"0": 6, "1": 5}) == {
        "observed_pairs": 1,
        "all_pairs": 2,
        "bounds": [0.5, 1.0],
    }


def test_v1_order_audit_distinguishes_raw_generation_from_storage_order():
    import json
    from scripts.reviewer_criteria import strong_gate
    from .stage1.v1_control import judge, schema_order

    schema = strong_gate.numbered_schema()
    item = {"level": 2, "excerpt_ids": [1, 2], "reason_zh": "有具体结果。", "half_step_zh": ""}
    ans = {
        "judgments": dict.fromkeys(strong_gate.DIMS, item),
        "main_claim_zh": "模拟比较两个模型。",
        "reservations_zh": dict.fromkeys(strong_gate.DIMS, "只报告一个设置。"),
        "recognized": False,
        "unusable": False,
        "exclusion_reason_zh": "",
        "calibrated_peer_score": 66,
        "listed_order_tiebreak": False,
        "support_roles": {"scope": [1], "results": [2]},
    }
    row = {
        "body": {
            "text": {"format": {"schema": schema}},
            "input": [
                {},
                {
                    "content": json.dumps(
                        {"introduction": "[1] This is the scope.\n[2] These are the results."}
                    )
                },
            ],
        }
    }
    answer = schema_order(ans, schema)
    archived = {
        "response_id": "response1",
        "job_id": "job1",
        "answer": json.loads(json.dumps(answer, sort_keys=True)),
    }
    state, v = judge(row, archived, archived | {"answer": answer})
    assert state == "scored" and v["strict_score"] == 8
    state, v = judge(row, archived, archived)
    assert state == "invalid_v1_generation_order" and v["strict_score"] is None
    assert v["order_normalized_score"] == 8 and v["quote_ok"] and v["indices_ok"]
