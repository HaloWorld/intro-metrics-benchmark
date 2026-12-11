from copy import deepcopy
from decimal import Decimal

import numpy as np
import pytest

from evaluation.eda_report.stats import partial, z
from evaluation.reliability_audit.cohorts import read
from evaluation.reliability_audit.protocol import reject_duplicate_responses, validate
from evaluation.reliability_audit.test_audit import answer, paper, record
from evaluation.rubric_v2_pilot.analysis import Panel
from publication_review import batch
from publication_review.model import canonical, sha
from publication_review.reader import request_for
from publication_review.storage import dump

from . import analysis, protocol, runner
from .models import conditional_signal, type_effects


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("离线测试尝试连接外部服务")

    monkeypatch.setattr(batch, "request", forbidden)


def req(p, key="r1"):
    original = request_for("v1", {"introduction": p["blocks"]})
    return protocol.make_request(
        p["blocks"], key, protocol.rubric_pair(), sha(canonical(original["body"]))
    )


def test_three_additions_only_and_exact_frozen_wire():
    p = paper()
    original = request_for("v1", {"introduction": p["blocks"]})
    new = req(p)
    old, tuned = protocol.rubric_pair()
    assert all(tuned.count(m) == 1 for m in protocol.MARKERS) and tuned.count(
        "④"
    ) == old.count("④")
    assert new["body"]["max_output_tokens"] == 4000
    assert new["body"]["input"][0]["content"].count(tuned) == 1
    reverted = deepcopy(new["body"])
    reverted["input"][0]["content"] = reverted["input"][0]["content"].replace(
        tuned, old
    )
    assert reverted == original["body"]
    assert req(p, "r2")["body"] == new["body"]
    with pytest.raises(ValueError, match="冻结 V1 请求"):
        protocol.make_request(
            {"I0001": "Changed."}, "key", (old, tuned), sha(canonical(original["body"]))
        )


def test_frozen_half_grades_roles_quotes_and_duplicate_ids():
    p = paper()
    r = req(p)

    def checked(a):
        return validate(p, "r1", r, record(r, a))

    assert checked(answer(2.5))["total"] == 10
    a = answer(2.5)
    a["judgments"]["advance"]["half_step_zh"] = ""
    assert checked(a)["status"] == "citation_or_schema_fail"
    a = answer()
    a["support_roles"]["scope"] = [2]
    assert checked(a)["status"] == "citation_or_schema_fail"
    a = answer()
    a["judgments"]["advance"]["excerpt_ids"] = [1, 1]
    assert checked(a)["status"] == "citation_or_schema_fail"
    masked = paper(text="Under [URL] a result is known. Another finding.")
    row = req(masked)
    assert validate(masked, "r1", row, record(row, answer()))["redaction"]
    first = checked(answer())
    second = {**deepcopy(first), "slot": "r2"}
    rec = {"1": first, "2": second}
    reject_duplicate_responses(rec)
    assert all(
        x["status"] == "api_error" and "dims" not in x and x["billing"]["usd"]
        for x in rec.values()
    )


def test_joint_reservation_limit_and_idempotence(tmp_path):
    groups = {name: [{"custom_id": name}] for name in ("v15-r1", "v15-r2")}
    plan = {
        "study_id": "s",
        "slots": [{"batch": n, "reserve_usd": "4"} for n in groups],
    }
    dump(tmp_path / "budget.json", {"study_id": "s", "cap_usd": "8", "groups": {}})
    plan["slots"][1]["reserve_usd"] = "4.0001"
    with pytest.raises(ValueError, match="超出"):
        runner.reserve_all(tmp_path, plan, groups)
    assert not read(tmp_path / "budget.json")["groups"]
    plan["slots"][1]["reserve_usd"] = "4"
    runner.reserve_all(tmp_path, plan, groups)
    runner.reserve_all(tmp_path, plan, groups)
    assert (
        sum(
            Decimal(e["committed_usd"])
            for e in read(tmp_path / "budget.json")["groups"].values()
        )
        == 8
    )


def test_eight_boundaries_long_jump_threshold_equality_and_missing():
    papers = [{"corpus": "screen", "tier": "Reject", "edition": "ICLR-2023"}] * 3
    panel = Panel(papers, 30)
    v = np.zeros((3, 2, 5))
    v[0, :, 1] = [1, 3]
    v[1, :, 1] = [2, 2.5]
    v[2] = np.nan
    w = v.copy()
    w[0, :, 1] = [1.5, 2]
    common = np.array([True, True, False])
    bd = analysis.boundaries(panel, [v, w], common)
    tab = bd["by_dimension"]["advance"]
    assert len(tab) == 8 and tab["1.5↔2"]["V1"]["estimate"] == 1
    assert (
        tab["2↔2.5"]["V1"]["estimate"] == 2 and tab["2↔2.5"]["delta"]["estimate"] == -1
    )
    assert tab["2↔2.5"]["V1"]["missing_bounds"] == [2, 3]
    assert sum(x["V1"]["estimate"] for x in tab.values()) == 5
    t = np.array(
        [
            [[8, 2, 2, 2, 2], [8, 1.5, 2.5, 2, 2]],
            [[7, 1, 2, 2, 2], [7, 1, 1.5, 2.5, 2]],
        ],
        float,
    )
    assert analysis.advice_band(t).tolist() == [[0, 1], [1, 2]]
    s = analysis.compare_stability(
        panel.sub(np.array([True, True, False])),
        [t, t],
        np.ones(2, bool),
        [analysis.advice_band(t)] * 2,
    )
    assert (
        s["V1"]["cancellation"]["estimate"] == 1
        and s["delta"]["advice_flip"]["estimate"] == 0
    )


def demo():
    people = []
    rng = np.random.default_rng(715)
    for corpus, gs in protocol.QUOTAS.items():
        for (edition, tier), n in gs.items():
            for j in range(n):
                i = len(people)
                p = paper(
                    corpus=corpus,
                    ident=f"p{i}",
                    tier="Poster" if tier == "Accept" else tier,
                    typ=list(protocol.TYPES)[(i * 3) % 4],
                    text=f"Measured result number {i}. The condition is fixed.",
                )
                p.update(edition=edition, carrier="pdf" if j % 3 else "txt")
                people.append(p)
    # Common, correlated synthetic rounds with all dimensions variable.
    base = rng.integers(0, 9, (len(people), 4)) / 2
    other = np.clip(base + rng.integers(-1, 2, base.shape) / 2, 0, 4)
    dims = np.stack((base, other), axis=1)
    score = np.concatenate((dims.sum(2)[:, :, None], dims), axis=2)
    human = {
        p["id"]: {"mean": float(t)}
        for p, t in zip(people, base[:, 3] + rng.normal(size=len(people)))
        if p["corpus"] == "screen"
    }
    return people, score, human


def test_partial_correlations_match_eda_and_type_effect_is_paired():
    people, scores, human = demo()
    panel = Panel(people, 70)
    ok = np.ones(len(people), bool)
    out = conditional_signal(panel, [scores, scores], human, ok)
    ix = [i for i, p in enumerate(people) if p["corpus"] == "screen"]
    ed = np.array([people[i]["edition"] for i in ix])
    x = scores[ix, :, 1:].mean(1)
    for target in ("accept", "early_human"):
        xx = x.copy()
        yy = np.array(
            [
                people[i]["tier"] != "Reject"
                if target == "accept"
                else human[people[i]["id"]]["mean"]
                for i in ix
            ],
            float,
        )
        if target == "early_human":
            for e in set(ed):
                m = ed == e
                xx[m], yy[m] = z(xx[m]), z(yy[m])
        expected = partial(xx, yy, ed)
        for d, (r, gain) in zip(protocol.DIMS, expected):
            rec = out[target]["dimensions"][d]
            assert rec["partial_r"]["V1"]["estimate"] == pytest.approx(r)
            assert rec["incremental_r2"]["V1"]["estimate"] == pytest.approx(gain)
    result = type_effects(panel, [scores[:, :, 0]] * 2, ok)
    assert result["models"]["also_carrier"]["delta"]["ci95"] == [0, 0]
    assert 0 < result["models"]["corpus_edition_tier"]["V1"]["permutation_p"] <= 1


def test_predeclared_doors_include_equality_and_insufficient_results():
    m = lambda v: {"estimate": v}
    s = {
        "boundaries": {"hotspot_deltas": [-1, 0, 0, 0]},
        "stability": {"delta": {"total/SEM": m(0), "ICC": m(0)}},
        "external": {"screen": {"auc_delta": {"mean": m(-0.02)}}},
        "missing_and_cost": {"delta_missing": {"ci95": [0, 0.05]}},
    }
    gates = read(protocol.HERE / "gates.json")
    assert analysis.decision(s, gates, "sum_decreases")["recommendation"].startswith(
        "Go"
    )
    assert (
        analysis.decision(s, gates, "each_decreases")["recommendation"]
        == "Keep Frozen V1"
    )
    s["stability"]["delta"]["ICC"] = m(None)
    assert analysis.decision(s, gates)["recommendation"] == "Keep Frozen V1"


def test_mock_batches_to_report_and_restart_without_resending(tmp_path, monkeypatch):
    people, _, human = demo()
    base = {}
    context = {}
    for p in people:
        c, i = p["corpus"], p["id"]
        row = request_for("v1", {"introduction": p["blocks"]})
        context[f"{c}/{i}"] = {
            "text": p["text"],
            "joined_tails": p["joined_tails"],
            "v1_body_sha256": dict.fromkeys(("r1", "r2"), sha(canonical(row["body"]))),
        }
        for rnd in ("r1", "r2"):
            base[f"{c}/{i}/{rnd}"] = validate(p, rnd, row, record(row, answer()))
    old = tmp_path / "old"
    dump(old / "papers.json", people)
    dump(old / "v1.json", base)
    vocab = old / "tokenizer" / runner.VOCAB_FILE
    vocab.parent.mkdir()
    vocab.write_bytes(b"vocab")
    monkeypatch.setattr(runner, "S2", old)
    monkeypatch.setattr(runner, "VOCAB_SHA", runner.digest(vocab.read_bytes()))
    sources = {
        "stage2a": {
            n: runner.digest((old / n).read_bytes()) for n in ("papers.json", "v1.json")
        }
    }
    monkeypatch.setattr(
        runner, "materials", lambda: (people, base, context, human, sources)
    )
    monkeypatch.setattr(
        runner, "price", lambda *a: {"reserve_usd": ".04", "estimated_usd": ".01"}
    )
    compute = analysis.compute
    monkeypatch.setattr(analysis, "compute", lambda *a, **k: compute(*a, draws=40, **k))
    calls = []

    def transport(rows, cache):
        calls.append(cache.name)
        return {r["custom_id"]: record(r, answer()) for r in rows}

    monkeypatch.setattr(batch, "run", transport)
    work = tmp_path / "study"
    runner.preflight(work)
    assert not read(work / "budget.json")["groups"] and not calls
    report = runner.execute(work)
    assert (
        sorted(calls) == ["v15-r1", "v15-r2"]
        and report["execution"]["unique_response_ids"] == 120
    )
    assert (
        report["external"]["screen"]["pairs"] == 272
        and report["external"]["ccf_dev"]["pairs"] == 150
    )
    assert report["decision"]["recommendation"] == "Keep Frozen V1"
    dump(work / "hotspot-choice.json", {"rule": "each_decreases"})
    first = (work / "report.md").read_bytes()
    runner.execute(work)
    assert len(calls) == 2 and first == (work / "report.md").read_bytes()
