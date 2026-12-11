import functools
import gzip
import json
import operator
from copy import deepcopy
from decimal import Decimal

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from publication_review import batch
from publication_review.model import canonical, sha
from publication_review.reader import request_for
from publication_review.storage import dump

from . import cohorts, report, runner
from .cohorts import CCF, TIERS, TYPES, prepare_row, read
from .diagnostics import evidence_study, k_study
from .protocol import (
    DIMS,
    JUDGES,
    custom,
    group,
    make_row,
    registration,
    reject_duplicate_responses,
    validate,
)
from .statistics import Panel, auc, external, stability


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("离线测试尝试联网")

    monkeypatch.setattr(batch, "request", forbidden)


def paper(corpus="screen", ident="p", tier="Poster", typ="method", text=None):
    text = (
        text
        or "We evaluate a fixed design on one dataset. The result concerns only the measured conditions."
    )
    return prepare_row(
        {
            "corpus": corpus,
            "id": ident,
            "edition": "2025",
            "type": typ,
            "carrier": "native_pdf",
            "tier": tier,
            "source_sha256": sha(text),
        },
        text,
    )


def answer(level=2, ix=1):
    return {
        "main_claim_zh": "结论限于给定样本",
        "listed_order_tiebreak": False,
        "recognized": False,
        "unusable": False,
        "exclusion_reason_zh": "",
        "reservations_zh": dict.fromkeys(DIMS, "缺少扩展范围的证据。"),
        "judgments": {
            d: {
                "excerpt_ids": [ix],
                "reason_zh": "引言给出一项直接比较。",
                "half_step_zh": "有直接比较但条件不足。" if level % 1 else "",
                "level": level,
            }
            for d in DIMS
        },
        "support_roles": {"scope": [1], "results": [1]},
        "revisions": dict.fromkeys(DIMS, "说明适用范围。"),
        "paper_type": "method",
    }


def record(row, ans):
    return {
        "fingerprint": row["custom_id"],
        "route": "Batch",
        "model": batch.MODEL,
        "response_id": "resp-" + row["custom_id"],
        "usage": {
            "input_tokens": 300,
            "output_tokens": 100,
            "cached_input_tokens": 0,
            "cache_write_tokens": 0,
        },
        "status": "completed",
        "answer": ans,
    }


def only_grades(ans):
    return {
        k: (
            {
                d: {a: b for a, b in v.items() if a != "excerpt_ids"}
                for d, v in val.items()
            }
            if k == "judgments"
            else val
        )
        for k, val in ans.items()
        if k
        not in ("main_claim_zh", "listed_order_tiebreak", "paper_type", "support_roles")
    }


def scored(p, slot, levels, pack=None):
    return {
        "corpus": p["corpus"],
        "paper_id": p["id"],
        "slot": slot,
        "status": "valid",
        "attempted": True,
        "total": sum(levels),
        "dims": levels,
        "pack": pack
        or {
            "main_claim_zh": "同一主张",
            "support_roles": {"scope": [1], "results": [1]},
            "excerpt_ids": {key: [1] for key in DIMS},
        },
    }


def test_grade_schema_product_evidence_and_redaction():
    p = paper()
    r = make_row("s", p, "r1")
    assert r["body"] == request_for("v1", {"introduction": p["blocks"]})["body"]
    sel = validate(p, "r1", r, record(r, answer()))
    assert sel["status"] == "valid"
    judge = make_row("s", p, "e1_j1", sel["pack"])
    assert set(json.loads(judge["body"]["input"][1]["content"])["fixed_evidence"]) == {
        "main_claim_zh",
        "excerpt_ids",
        "support_roles",
    }
    schema = Draft202012Validator(judge["body"]["text"]["format"]["schema"])
    assert not schema.is_valid(answer()) and schema.is_valid(only_grades(answer(2.5)))
    j = validate(p, "e1_j1", judge, record(judge, only_grades(answer(2.5))), sel)
    assert j["total"] == 10 and j["pack"] == sel["pack"]
    p = paper(
        text="This text contains [URL]. The comparison holds under the stated conditions."
    )
    r = make_row("s", p, "r1")
    bad = validate(p, "r1", r, record(r, answer()))
    assert bad["status"] == "citation_or_schema_fail" and bad["redaction"]
    ok = validate(p, "r1", r, record(r, answer(ix=2)))
    assert ok["status"] == "valid"
    assert (
        validate(p, "r1", r, record(r, {**answer(), "recognized": True}))["status"]
        == "recognized"
    )


def test_three_fuses_before_batch(monkeypatch, tmp_path):
    assert not runner.fuses(32, 320, 50, [])
    assert len(runner.fuses(33, 320, Decimal("50.01"), ["bad sha"])) == 3
    monkeypatch.setattr(
        runner,
        "load_papers",
        lambda: (_ for _ in ()).throw(ValueError("fingerprint mismatch")),
    )
    result = runner.execute(tmp_path)
    assert result["status"] == "halted" and not (tmp_path / "batch-cache").exists()
    assert read(tmp_path / "summary.json")["empirical_results"] is None


def test_screen_allowlist_filters_before_json_and_binds_both_digests(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(cohorts, "RELEASE", tmp_path)
    text = "A test introduction"
    roster = [
        {
            "blind_id": f"p{i}",
            "id": str(i),
            "edition": "test",
            "tier": t,
            "type": "method",
            "carrier": "native_pdf",
            "introduction_sha256": sha(text + str(i)),
        }
        for i, t in enumerate(
            functools.reduce(
                operator.iadd, ([t] * n for t, n in zip(TIERS, (40, 112, 26, 22))), []
            )
        )
    ]
    with gzip.open(tmp_path / "screen.jsonl.gz", "wt") as f:
        for r in roster:
            f.write(json.dumps(r) + "\n")

    def archive(wrong):
        with gzip.open(tmp_path / "intros.jsonl.gz", "wb") as f:
            f.write(
                b'{"edition":"x","blind_id":"offroster","introduction":INTENTIONALLY_INVALID}\n'
            )
            for i, r in enumerate(roster):
                row = {
                    "edition": "test",
                    "blind_id": r["blind_id"],
                    "introduction": text + str(i),
                    "introduction_sha256": r["introduction_sha256"],
                }
                if wrong and not i:
                    row["introduction"] += "!"
                f.write(json.dumps(row).encode() + b"\n")

    archive(False)
    assert len(list(cohorts.screen_inputs())) == 200
    archive(True)
    with pytest.raises(ValueError, match="指纹"):
        list(cohorts.screen_inputs())


def test_stratified_subset_and_independent_ids():
    ps = [
        paper(ident=f"{typ}{i}", typ=typ, tier=TIERS[i % 4])
        for typ in TYPES
        for i in range(12)
    ]
    for i, p in enumerate(ps):
        p["carrier"] = ("native_pdf", "initial_md_tex", "transcript")[i % 3]
    sub = cohorts.subset(ps)
    assert sub == cohorts.subset(ps[::-1]) and len(set(sub)) == 40
    for typ in TYPES:
        chosen = [p for p in ps if p["id"] in sub and p["type"] == typ]
        assert (
            len(chosen) == 10
            and len({p["carrier"] for p in chosen}) == 3
            and len({p["tier"] for p in chosen}) == 4
        )
    p = ps[0]
    assert make_row("s", p, "r1")["body"] == make_row("s", p, "r2")["body"]
    assert custom("s", p, "r1") != custom("s", p, "r2")
    assert group(p, "e1_j1") != group(p, "e1_j2") and group(p, "e1_j1") == group(
        p, "e2_j1"
    )
    records = {
        str(i): {
            "response_id": "dup",
            "corpus": "screen",
            "paper_id": k,
            "status": "valid",
            "total": 9,
        }
        for i, k in enumerate(("one", "two", "one"))
    }
    reject_duplicate_responses(records)
    assert [x["status"] for x in records.values()] == [
        "api_error",
        "valid",
        "api_error",
    ]
    assert "total" not in records["0"]


def test_budget_atomic_and_immutable(tmp_path):
    p = {"study_id": "s"}
    dump(tmp_path / "budget.json", {"study_id": "s", "cap_usd": "50", "groups": {}})
    one = {"q": {"custom_id": "q", "body": {}}}
    runner.reserve_groups(tmp_path, p, {"one": (one, Decimal(20))})
    runner.reserve_groups(tmp_path, p, {"one": (one, Decimal(20))})
    with pytest.raises(ValueError, match="50"):
        runner.reserve_groups(tmp_path, p, {"two": (one, Decimal("30.01"))})
    assert list(read(tmp_path / "budget.json")["groups"]) == ["one"]
    with pytest.raises(ValueError, match="不同"):
        runner.reserve_groups(tmp_path, p, {"one": (one, Decimal(19))})


def test_transport_mock_complete_resume_and_dependencies(tmp_path, monkeypatch):
    # Exercise the transport and ledger without external files, vocabularies, or network.
    from . import protocol

    class OfflineEncoding:
        def encode(self, text, **kwargs):
            return text.split()

    monkeypatch.setattr(protocol, "encoder", lambda directory: OfflineEncoding())
    p, q = paper(), paper("ccf_dev", "q", "A")
    plan = registration([p, q], [p["id"]], tmp_path / "tokenizer")
    dump(tmp_path / "request_plan.json", plan)
    dump(tmp_path / "papers.json", [p, q])
    dump(
        tmp_path / "budget.json",
        {"study_id": plan["study_id"], "cap_usd": "50", "groups": {}},
    )
    monkeypatch.setattr(runner, "stage0", lambda work: {"status": "ready"})
    monkeypatch.setattr(report, "analyze", lambda work: read(work / "results.json"))
    calls = []

    def send(rows, cache):
        calls.append(cache.name)
        ret = {}
        for row in rows:
            slot = next(
                s["slot"] for s in plan["slots"] if s["custom_id"] == row["custom_id"]
            )
            a = only_grades(answer()) if slot in JUDGES else answer()
            if slot == "r2" and cache.name == "screen-r2":
                a["unusable"] = True
            ret[row["custom_id"]] = record(row, a)
        return ret

    monkeypatch.setattr(batch, "run", send)
    results = runner.execute(tmp_path)
    assert len(calls) == len(set(calls)) == 7 and len(results) == 9
    assert sorted(
        r["slot"] for r in results.values() if r["status"] == "dependency_missing"
    ) == ["e2_j1", "e2_j2"]
    assert runner.execute(tmp_path) == results and len(calls) == 7


def test_statistics_equal_weight_ties_bounds_and_same_edition():
    p1, p2 = paper(ident="1"), paper("ccf_dev", "2", "A")
    for p, ds in [
        (p1, ([2, 2, 2, 2], [2.5, 1.5, 2, 2], [2, 2, 2, 2])),
        (p2, ([1, 1, 1, 1], [2, 1, 1, 1])),
    ]:
        p["scores"] = {s: scored(p, s, list(v)) for s, v in zip(("r1", "r2", "r3"), ds)}
    z = stability(Panel([p1, p2], 50), [1] * 33)
    assert z["metrics"]["total/SEM"]["estimate"] == pytest.approx(0.5)
    assert z["metrics"]["cancellation"]["estimate"] == pytest.approx(1 / 3)
    assert z["metrics"]["floor_flip"]["estimate"] == pytest.approx(1 / 3)
    p1["scores"]["r3"] = {"status": "recognized"}
    z = stability(Panel([p1, p2], 50), [1] * 33)
    assert (
        z["coverage"]["missing_papers"]["recognized"] == 1
        and z["metrics"]["total/equal"]["missing_bounds"][0]
        < z["metrics"]["total/equal"]["missing_bounds"][1]
    )
    g = [
        paper(ident=str(i), tier=t)
        for i, t in enumerate(["Reject", "Poster", "Reject", "Poster"])
    ]
    for i in (2, 3):
        g[i]["edition"] = "other"
    m, _ = auc(Panel(g, 10000), [9, 10, 0, 0], "Accept-Reject")
    assert (
        m["N_comparable_pairs"] == 2
        and m["AUC"]["estimate"] == 0.75
        and m["tie_fraction"]["estimate"] == 0.5
    )
    m, _ = auc(Panel(g, 40), [9, 10, 0, np.nan], "Accept-Reject")
    assert m["AUC"]["missing_bounds"] == [0.5, 1.0]


def test_k_aggregation_and_variance_decomposition():
    group = [paper(ident=str(i), tier=t) for i, t in enumerate(TIERS)]
    for i, p in enumerate(group):
        p["scores"] = {s: scored(p, s, [i] * 4) for s in ("r1", "r2", "r3")}
        for j, s in enumerate(("e1_j1", "e1_j2", "e2_j1", "e2_j2")):
            p["scores"][s] = scored(p, s, [j // 2] * 4)
        p["scores"]["r2"]["pack"] = deepcopy(p["scores"]["r2"]["pack"])
        p["scores"]["r2"]["pack"]["excerpt_ids"]["advance"] = [2]
    z = evidence_study(group, 31, {})
    assert (
        z["different_evidence"]["metrics"]["total/between_selection_variance_fraction"][
            "estimate"
        ]
        == 1
    )
    assert z["different_evidence"]["metrics"]["total/same_pack_SEM"]["estimate"] == 0
    k = k_study(group, 31)
    assert k["metrics"]["K_for_95pct_halfwidth_strictly_below_half"]["estimate"] == 1
    assert k["auc"]["ordinal"]["K3_total_mean_minus_K1"]["estimate"] == 0
    assert external(group, 20)["range"]["ordinal"]["metric"]["estimate"] == 0


def test_full_readable_report_offline_and_claim_review(tmp_path):
    from publication_review.storage import digest

    from .protocol import RUNS

    people = [paper("screen", f"s{i}", t, TYPES[i % 4]) for i, t in enumerate(TIERS)]
    people += [paper("ccf_dev", f"d{i}", t, TYPES[i % 4]) for i, t in enumerate(CCF)]
    plan = {"study_id": "trial", "subset": ["s0", "s1"], "slots": []}
    results = {}
    for i, p in enumerate(people):
        extra = JUDGES if p["id"] in plan["subset"] else ()
        for s in (*RUNS[p["corpus"]], *extra):
            k = custom("trial", p, s)
            spec = {
                "custom_id": k,
                "corpus": p["corpus"],
                "paper_id": p["id"],
                "slot": s,
            }
            plan["slots"].append(spec)
            r = scored(p, s, [float(i % 4)] * 4)
            if s == "r2" and extra:
                r["pack"]["main_claim_zh"] = "同义表达"
            r.update(custom_id=k, response_id="receipt-" + k)
            if s == "r2" and p["id"] == "d3":
                r.update(status="recognized")
            results[k] = r
    for name, value in (
        ("papers", people),
        ("request_plan", plan),
        ("results", results),
        ("budget", {"groups": {}}),
        ("stage0", {}),
    ):
        dump(tmp_path / (name + ".json"), value)
    dump(
        tmp_path / "results.lock.json",
        {
            "study_id": "trial",
            "results_sha256": sha(canonical(results)),
            "papers_sha256": digest((tmp_path / "papers.json").read_bytes()),
        },
    )
    output = report.analyze(tmp_path, draws=29)
    assert all(
        k in output for k in ("stability", "external", "K3", "evidence", "dimensions")
    )
    assert output["claim_pairs_awaiting_semantic_review"] == 2
    assert output["stability"]["ccf_dev"]["coverage"]["N_registered"] == 4
    assert output["stability"]["ccf_dev"]["coverage"]["N_valid"] == 3
    assert "N_attempted" in (tmp_path / "report.md").read_text()
    form = read(tmp_path / "claim-review-template.json")
    assert all(set(r) == {"claims", "reason", "same"} for r in form.values())
    for r in form.values():
        r.update(same=True, reason="主结果及限定相同")
    dump(tmp_path / "claim-review.json", form)
    lookup = {p["id"]: p for p in people}
    for p in people:
        p["scores"] = {}
    for r in results.values():
        lookup[r["paper_id"]]["scores"][r["slot"]] = r
    votes, pending = report.claim_adjudication(tmp_path, people[:2])
    assert len(votes) == 2 and not pending


def test_redaction_gate_uses_papers_and_persists_zero_ledger(tmp_path, monkeypatch):
    from . import protocol

    population = [
        paper(
            ident=f"{t}-{i}",
            typ=t,
            text="One [URL] reference. Another [URL] reference."
            if i < 2
            else "A measured comparison. A fixed test.",
        )
        for t in TYPES
        for i in range(10)
    ]
    monkeypatch.setattr(runner, "load_papers", lambda: population)
    monkeypatch.setattr(
        protocol,
        "price",
        lambda *args: {"estimated_usd": "0.001", "reserve_usd": "0.01"},
    )
    state = runner.execute(tmp_path)
    assert state["status"] == "halted" and state["submitted_confirmed"] == 0
    assert (
        state["scan"]["screen"]["hit_papers"] == 8
        and state["scan"]["screen"]["hit_blocks"] == 16
    )
    assert state["subset_counts"] == dict.fromkeys(TYPES, 10)
    assert read(tmp_path / "budget.json")["groups"] == {}
    assert not (tmp_path / "batch-cache").exists()


def test_terminal_download_failure_keeps_paid_job_resumable(tmp_path, monkeypatch):
    plan = {"study_id": "s"}
    dump(tmp_path / "budget.json", {"study_id": "s", "cap_usd": "50", "groups": {}})
    row = make_row("s", paper(), "r1")
    bundle = ({row["custom_id"]: row}, Decimal(1))
    runner.reserve_groups(tmp_path, plan, {"screen-r1": bundle})
    tag = read(tmp_path / "budget.json")["groups"]["screen-r1"]["input_sha"]
    state = tmp_path / "batch-cache" / "screen-r1" / tag / "state.json"
    dump(state, {"status": "completed", "job_id": "one-paid-job", "output": "one-file"})

    def interrupted(*args):
        raise RuntimeError("download interrupted")

    monkeypatch.setattr(batch, "run", interrupted)
    with pytest.raises(RuntimeError, match="interrupted"):
        runner.execute_group(tmp_path, plan, "screen-r1", bundle)
    assert not (tmp_path / "groups" / "screen-r1" / "receipts.json").exists()
    assert read(tmp_path / "budget.json")["groups"]["screen-r1"]["state"] == "reserved"
    fetched = {row["custom_id"]: record(row, answer())}
    monkeypatch.setattr(batch, "run", lambda *args: fetched)
    assert runner.execute_group(tmp_path, plan, "screen-r1", bundle) == fetched
