import json
from decimal import Decimal

import numpy as np
import pytest

from evaluation.reliability_audit.cohorts import read
from publication_review.model import sha
from publication_review.reader import request_for
from publication_review.storage import dump

from . import protocol, runner
from .analysis import compute, gate
from .diagnostics import optional_mean_bounds
from .external import auc, correlations
from .human import human_after_seal, join_reviews
from .reliability import aggregate, curve, medoid_analysis
from .statistics import Panel, binomial_upper


def test_allowlist_and_frozen_wire():
    i = "a" * 24
    t = "We examine a benchmark. The bound applies to a finite graph."
    h = sha(t)
    m = {
        "blind_id": i,
        "edition": "ICLR-2023",
        "tier": "Poster",
        "type": "theory",
        "carrier": "transcript",
        "review_count": 1,
        "introduction_sha256": h,
    }
    unrelated = b'{"edition":"ICLR-2023","blind_id":"bbbbbbbbbbbbbbbbbbbbbbbb",not JSON'
    src = {
        "edition": "ICLR-2023",
        "blind_id": i,
        "introduction_sha256": h,
        "introduction": t,
    }
    line = json.dumps(src).encode()
    p = protocol.select_intros([unrelated, line], {i: m})[0]
    req = [protocol.request(p, s, "study") for s in protocol.SLOTS]
    assert len({r["custom_id"] for r in req}) == 8
    assert all(
        r["body"] == request_for("v1", {"introduction": p["blocks"]})["body"]
        for r in req
    )
    assert p["source_sha256"] == p["text_sha256"] == h
    for lines in ([line, line], [unrelated], [line.replace(h.encode(), b"0" * 64)]):
        with pytest.raises(ValueError):
            protocol.select_intros(lines, {i: m})


def test_wave_reserve_and_no_premature_release(tmp_path):
    groups = {s: [{"custom_id": s, "body": {"foo": "bar"}}] for s in protocol.SLOTS}
    plan = {
        "study_id": "x",
        "waves": {w: {"reserve_usd": "36"} for w in "ab"},
        "slots": [{"slot": s, "reserve_usd": "9"} for s in groups],
    }
    path = tmp_path / "budget.json"
    dump(
        path,
        {"study_id": "x", "cap_usd": "60", "peak_usd": "0", "groups": {}, "waves": {}},
    )
    runner.reserve(tmp_path, plan, groups, "a")
    runner.reserve(tmp_path, plan, groups, "a")
    assert Decimal(read(path)["peak_usd"]) == 36
    with pytest.raises(ValueError, match="尚未"):
        runner.reserve(tmp_path, plan, groups, "b")
    ledger = read(path)
    ledger["waves"]["a"]["state"] = "settled"
    dump(path, ledger)
    dump(tmp_path / "wave-a.lock.json", {})
    with pytest.raises(ValueError, match="超过"):
        runner.reserve(tmp_path, plan, groups, "b")
    assert set(read(path)["groups"]) == set(protocol.WAVES["a"])
    for v in ledger["groups"].values():
        v["committed_usd"] = "2"
    dump(path, ledger)
    runner.reserve(tmp_path, plan, groups, "b")
    assert Decimal(read(path)["peak_usd"]) == 44


def test_exact_bounds_k4_tolerance_ties_and_warnings():
    assert binomial_upper(0, 200) == pytest.approx(1 - 0.05 ** (1 / 200))
    assert binomial_upper(1, 10) == pytest.approx(0.3941633024)
    assert binomial_upper(0, 0) is None and binomial_upper(4, 4) == 1
    dims = np.array([[[1.5, 2, 2, 2], [2.5, 2, 2, 2], [2, 2, 2, 2], [2, 2, 2, 2]]] * 4)
    x = np.concatenate((dims.sum(2)[:, :, None], dims), axis=2)
    x[1, 3] = np.nan
    x[2, 2:] = np.nan
    a = aggregate(x, 4, 3)
    full = aggregate(x, 4, 4)
    assert a["ok"].tolist() == [True, True, False, True] and full["ok"].sum() == 2
    assert a["medoid"].tolist() == [2, 2, -1, 2] and a["warning"][1, 0] == 1
    b = x.copy()
    b[0, :, 0] += 1
    b[0, :, 1] += 1
    g = aggregate(b, 4, 3)
    panel = Panel([{"edition": "E", "tier": "Poster"}] * 4, 60)
    c = curve(panel, a, g)
    assert c["jump_1"]["events"] == 1 and c["paired"] == 3
    assert c["sem"]["estimate"] == pytest.approx((1 / 6) ** 0.5)
    assert c["jump_1"]["missing_bounds"] == [0.25, 0.5]
    assert medoid_analysis(panel, a, g)["a"]["same_advice"]["events"] == 3


def test_within_edition_auc_and_reweighted_ranks():
    pp = [
        {"edition": "x", "tier": t} for t in ("Oral", "Poster", "Reject", "Reject")
    ] + [{"edition": "y", "tier": "Oral"}]
    p = Panel(pp, 30)
    x = np.array([4.0, 3.0, 3.0, np.nan, 100.0])
    rec = np.array([False, False, False, True, False])
    m, _ = auc(p, x, rec, "accept")
    assert (
        m["registered_pairs"] == 4 and m["valid_pairs"] == 2 and m["estimate"] == 0.75
    )
    assert m["recognized_bounds"] == [0.375, 0.875] and m["missing_bounds"] == [
        0.375,
        0.875,
    ]
    assert auc(p, x, rec, "oral")[0]["estimate"] == 1
    human = np.array([3.0, 2.0, 2.0, 1.0, 4.0])
    corr = correlations(p, x, human)
    assert corr["spearman"][0]["estimate"] == pytest.approx(1)
    for a in corr.values():
        assert np.allclose(a[1][np.isfinite(a[1])], 1)
    assert optional_mean_bounds([2.0, 4.0], [1.0, 10.0], 1, 10) == (7 / 3, 16 / 3)


def test_human_closed_before_seal_and_version_match(tmp_path):
    with pytest.raises(FileNotFoundError):
        human_after_seal(tmp_path, [])
    i = "a" * 24
    z = "b" * 24
    a = {
        "edition": "X",
        "blind_id": i,
        "id": "r",
        "text": "note",
        "text_sha256": sha("note"),
        "modified_ms": 40,
        "source": "archive",
        "first_author_reply_ms": 41,
    }
    b = {
        **{
            k: a[k]
            for k in ("edition", "blind_id", "text_sha256", "modified_ms", "source")
        },
        "note_id": "r",
        "status": "verified",
        "rating": 8,
    }
    line = lambda x: json.dumps(x).encode()
    skip = b'{"blind_id":"' + z.encode() + b'",unparseable'
    assert join_reviews({i: "X"}, [skip, line(a)], [line(b)])["papers"][i]["mean"] == 8
    assert (
        join_reviews({i: "X"}, [line(a)], [line({**b, "modified_ms": 41})])["papers"][
            i
        ]["mean"]
        is None
    )


def synthetic():
    pp = []
    res = {}
    slots = []
    human = {}
    for i in range(32):
        id = str(i)
        ed = ("x", "y")[i // 16]
        tier = ("Poster", "Reject", "Oral", "Spotlight")[(i // 4 + i % 3) % 4]
        pp.append(
            {
                "id": id,
                "edition": ed,
                "tier": tier,
                "type": ("theory", "method", "empirical", "resource")[i % 4],
                "carrier": ("one", "two")[i % 2],
                "corpus": "confirmation",
            }
        )
        human[id] = {"mean": float(1 + i % 7), "n_notes": 2, "n_verified": 2}
        for j, slot in enumerate(protocol.SLOTS):
            key = id + "-" + slot
            d = [(i * 3 + l * 2 + j % 3) % 7 / 2 for l in range(4)]
            status = "recognized" if i == 0 and j % 4 != 0 else "valid"
            res[key] = {
                "custom_id": key,
                "paper_id": id,
                "slot": slot,
                "corpus": "confirmation",
                "status": status,
                "response_id": "resp_" + key,
                "total": sum(d),
                "dims": d,
                "billing": {
                    "usd": ".01",
                    "usage": {
                        "input_tokens": 1000,
                        "output_tokens": 200,
                        "cached_input_tokens": 0,
                        "cache_write_tokens": 0,
                    },
                },
            }
            slots.append(
                {"custom_id": key, "paper_id": id, "slot": slot, "reserve_usd": ".05"}
            )
    return (
        pp,
        res,
        {"rules": read(protocol.HERE / "rules.json"), "slots": slots},
        {"papers": human, "status": {"verified": 64}},
    )


def test_complete_analysis_and_gates():
    pp, res, plan, h = synthetic()
    s, rows = compute(pp, res, plan, h, draws=50)
    assert (
        len(rows) == 32 and len(s["curves"]) == 5 and s["curves"]["4"]["paired"] == 31
    )
    assert s["missing"]["all"]["recognized"]["slots"] == 6
    assert s["cost"]["known_usd"] == "2.56"
    assert s["external"]["accept"]["levels"]["k1_mean"]["registered_pairs_mean"] > 0
    assert s["types"]["type_partial_r2"]["papers"] == 31
    k = s["curves"]["4"]
    k["sem"]["estimate"] = 0.25
    k["halfwidth"]["estimate"] = 0.49
    k["band_flip"]["ci95"] = [0, 0.059]
    k["jump_1"]["exact_upper95"] = 0.0301
    for side in "ab":
        k[side + "_available"]["estimate"] = 0.95
    s["external"]["accept"]["levels"]["k4_mean"]["ci95"] = [0.501, 0.8]
    s["external"]["accept"]["delta"]["k4_mean-k1"]["estimate"] = 0
    assert gate(s, plan["rules"])["recommendation"] == "Go"
    k["band_flip"]["ci95"][1] = 0.06
    assert not gate(s, plan["rules"])["criteria"]["advice_flip"]
    k["halfwidth"]["estimate"] = 0.51
    k["sem"]["estimate"] = 0.26
    k["jump_1"]["exact_upper95"] = 0.03
    assert gate(s, plan["rules"])["criteria"]["error_precision_or_rare_jump"]


def test_cross_wave_duplicate_invalidates_both():
    from evaluation.reliability_audit.protocol import reject_duplicate_responses

    recs = {
        s: {
            "corpus": "confirmation",
            "paper_id": "x",
            "slot": s,
            "response_id": "same" if s in ("a1", "b2") else s,
            "status": "valid",
            "total": 8,
            "dims": [2] * 4,
        }
        for s in protocol.SLOTS
    }
    reject_duplicate_responses(recs)
    assert {s for s, r in recs.items() if r["status"] == "api_error"} == {"a1", "b2"}
    assert "total" not in recs["a1"] and recs["b1"]["status"] == "valid"


def test_two_wave_transport_recovery_and_score_seal(tmp_path, monkeypatch):
    from evaluation.reliability_audit.test_audit import answer, paper, record
    from publication_review import batch

    from . import analysis

    p = paper(corpus="confirmation")
    groups = {s: [protocol.request(p, s, "test")] for s in protocol.SLOTS}
    plan = {
        "study_id": "test",
        "status": "ready",
        "rules": read(protocol.HERE / "rules.json"),
        "waves": {w: {"reserve_usd": "4"} for w in "ab"},
        "slots": [
            {
                "slot": s,
                "paper_id": p["id"],
                "custom_id": rows[0]["custom_id"],
                "reserve_usd": "1",
            }
            for s, rows in groups.items()
        ],
    }
    for name, value in (
        ("request_plan", plan),
        ("papers", [p]),
        (
            "budget",
            {
                "study_id": "test",
                "cap_usd": "60",
                "peak_usd": "0",
                "waves": {},
                "groups": {},
            },
        ),
    ):
        dump(tmp_path / (name + ".json"), value)
    monkeypatch.setattr(runner, "preflight", lambda work: (plan, groups, [p]))
    calls = []

    def mocked_batch(rows, cache):
        slot = cache.name
        if slot.startswith("b"):
            assert (tmp_path / "wave-a.lock.json").exists()
            assert read(tmp_path / "budget.json")["waves"]["a"]["state"] == "settled"
        calls.append(slot)
        value = answer()
        if slot == "b4":
            value["judgments"]["advance"]["excerpt_ids"] = [999]
        rr = record(rows[0], value)
        if slot in ("a1", "b1"):
            rr["response_id"] = "duplicate"
        return {rows[0]["custom_id"]: rr}

    monkeypatch.setattr(batch, "run", mocked_batch)

    def offline_report(work):
        assert (work / "scores.lock.json").exists()
        return {r["slot"]: r for r in read(work / "scores.json").values()}

    monkeypatch.setattr(analysis, "analyze", offline_report)
    s = runner.execute(tmp_path)
    assert s["b4"]["status"] == "citation_or_schema_fail" and s["b3"]["total"] == 8
    assert {k for k, v in s.items() if v["status"] == "api_error"} == {"a1", "b1"}
    assert runner.execute(tmp_path) == s and sorted(calls) == list(protocol.SLOTS)
