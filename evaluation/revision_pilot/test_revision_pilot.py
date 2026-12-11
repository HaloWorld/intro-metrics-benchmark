import json
import runpy
import sys
from hashlib import sha256
from zipfile import ZipFile

import pytest
from jsonschema import Draft202012Validator

from publication_review import batch
from publication_review.reader import request_for

from . import analyze_pilot as analysis
from . import run_regrade
from .common import DIMS, HERE, KINDS, WORK, dataset, fingerprint, key_for, read
from .export_blind_pack import GUIDE, READERS, export
from .import_human import agreement, import_ballots
from .methods import (
    PAIR_PROMPT,
    PAIR_SCHEMA,
    assessment_request,
    check_pair,
    check_single,
    combine,
)
from .prepare_pilot import prepare_pilot
from .runner import Job, execute, interpret, jobs_for, ledger_for, run_arms


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("离线测试禁止网络")

    monkeypatch.setattr(batch, "request", forbidden)


@pytest.fixture
def study(tmp_path):
    rows = []
    for i, kind in enumerate((*KINDS, "real_revision")):
        old, new = (
            tmp_path / f"private-chronology-{i}-{side}.txt" for side in ("old", "new")
        )
        old.write_text(
            f"The cohort in experiment {i} used a bounded query budget. "
            f"The result in trial {i} concerns only random inputs."
        )
        text = old.read_text()
        if kind == "real_revision":
            text += " Symmetry is required in the second setting."
        if kind == "paraphrase_null":
            text = text.replace("used", "employed")
        new.write_text(text)
        rows.append(
            {
                "pair_id": f"PRIVATE-PAIR-{i}",
                "paper_id": f"PRIVATE-PAPER-{i}",
                "pair_kind": kind,
                "paper_type": "theory",
                "format": "txt",
                "old_source": old.name,
                "new_source": new.name,
            }
        )
    (tmp_path / "manifest.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows)
    )
    prepare_pilot(tmp_path / "manifest.jsonl", tmp_path, seed="secret-for-tests")
    export(tmp_path)
    return tmp_path


def change_manifest(work, fn):
    path = work / "manifest.jsonl"
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    fn(rows)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    prepare_pilot(path, work)


def test_blinding_input_hashes_and_repeatable_preparation(study):
    data = dataset(study)
    key = key_for(study, data)
    assert {
        v["new_slot"]
        for v in key["pairs"].values()
        if v["pair_kind"] == "real_revision"
    } == {"A", "B"}
    assert prepare_pilot(study / "manifest.jsonl", study) == data
    assert (study / "blind_key.json").stat().st_mode & 0o077 == 0
    for code, views in data["pairs"].items():
        assert set(views) == {"A", "B"}
        eq = key["pairs"][code]["pair_kind"] == "exact_same_null"
        for field in ("text_sha256", "blocks_sha256"):
            assert (views["A"][field] == views["B"][field]) == eq
        for path in (study / "blind_packs").rglob("*"):
            if path.suffix == ".zip":
                with ZipFile(path) as packet:
                    assert sorted(packet.namelist()) == ["ballot.json", "read.md"]
                    assert all(
                        packet.read(n) == (path.with_suffix("") / n).read_bytes()
                        for n in packet.namelist()
                    )
            elif path.is_file():
                assert all(
                    s not in path.read_text()
                    for s in (
                        *KINDS,
                        "PRIVATE-",
                        "private-chronology",
                        "new_slot",
                        "secret-for-tests",
                    )
                )
        jobs = [
            assessment_request("A", views, "A"),
            assessment_request("B", views, "AB"),
        ]
        assert jobs[0] == request_for("v1", {"introduction": views["A"]["blocks"]})
        for req in jobs:
            assert code not in str(req["body"])
            assert all(
                x not in str(req["body"])
                for x in (*KINDS, "PRIVATE-", "private-chronology")
            )
    with pytest.raises(ValueError, match="格式"):
        change_manifest(study, lambda rows: rows[0].update(format="tex"))


@pytest.mark.parametrize(
    "change,rule",
    [
        (lambda rows: rows[1].update(paper_id=rows[0]["paper_id"]), "paper_id"),
        (lambda rows: rows[0].update(new_source=rows[0]["old_source"]), "类型"),
        (lambda rows: rows[1].update(old_source=rows[0]["old_source"]), "共用"),
    ],
)
def test_manifest_rejects_mislabelled_pairs(study, change, rule):
    with pytest.raises(ValueError, match=rule):
        change_manifest(study, change)


def fill_ballots(work, votes):
    paths = []
    for i, reader in enumerate(READERS):
        form = read(work / "blind_packs" / reader / "ballot.json")
        for code, entry in form["pairs"].items():
            verdict = votes[code][i]
            note = {
                "version": "A",
                "dimension": 3,
                "excerpt_ids": ["I0001"],
                "reason": "明确了查询预算的适用条件",
            }
            entry.update(
                verdict=verdict,
                changed_dims=[3],
                key_sentences=[note],
                remaining_gap=[note],
            )
        path = work / f"returned-{reader}.json"
        path.write_text(json.dumps(form, ensure_ascii=False))
        paths.append(path)
    return paths


def test_two_human_readers_unblinding_magnitude_kappa_and_conflict(study):
    codes = list(dataset(study)["pairs"])
    key = key_for(study, dataset(study))["pairs"]
    new = key[codes[0]]["new_slot"]
    votes = dict(
        zip(
            codes,
            [
                (new + "明显好", new + "略好"),
                ("无法区分", "无法区分"),
                ("B略好", "无法区分"),
                ("A略好", "B略好"),
            ],
        )
    )
    paths = fill_ballots(study, votes)
    result = import_ballots(paths, study)
    assert [(r["gold"], r["magnitude"]) for r in result["pairs"].values()] == [
        ("new_better", "clear"),
        ("no_change", "none"),
        ("reader_disagreement", None),
        ("reader_disagreement", None),
    ]
    assert result["agreement"]["exact_rate"] == 0.25
    assert agreement([(-2, -2), (0, 0), (2, 2)])["linear_weighted_kappa"] == 1
    assert agreement([(0, 0)])["linear_weighted_kappa"] is None
    with pytest.raises(ValueError, match="不同读者"):
        import_ballots([paths[0], paths[0]], study)
    form = read(paths[0])
    form["pairs"][codes[0]]["remaining_gap"][0]["excerpt_ids"] = ["I9999"]
    paths[0].write_text(json.dumps(form))
    with pytest.raises(ValueError, match="句子"):
        import_ballots(paths, study)


def pair_answer(verdict="X_better"):
    tie = verdict == "indistinguishable"
    note = {
        "dimension": "support",
        "x_excerpt_ids": ["I0001"],
        "y_excerpt_ids": ["I0001"],
        "explanation_zh": "检查假设所限定的范围",
    }
    return {
        "recognized": False,
        "unusable": False,
        "exclusion_reason_zh": "",
        "verdict": verdict,
        "magnitude": "none" if tie else "slight",
        "change_classification": "none" if tie else "mixed",
        "dimensions": dict.fromkeys(DIMS, verdict),
        "key_differences": []
        if tie
        else [{**note, "favors": verdict, "basis": "substantive_evidence_or_scope"}],
        "remaining_gaps": [{**note, "y_excerpt_ids": []}],
    }


def single_answer(levels=(3, 3, 3, 3)):
    return {
        "main_claim_zh": "有界预算下的结论",
        "listed_order_tiebreak": False,
        "recognized": False,
        "unusable": False,
        "exclusion_reason_zh": "",
        "reservations_zh": dict.fromkeys(DIMS, "仍需说明适用条件"),
        "judgments": {
            d: {
                "excerpt_ids": [1],
                "reason_zh": "原句支持结论",
                "half_step_zh": "已给出预算但仍缺边界。" if x % 1 else "",
                "level": x,
            }
            for d, x in zip(DIMS, levels)
        },
        "support_roles": {"scope": [1], "results": [1]},
        "revisions": dict.fromkeys(DIMS, "澄清适用范围"),
        "paper_type": "theory",
    }


def raw(answer, rid):
    return {
        "model": batch.MODEL,
        "id": rid,
        "status": "completed",
        "usage": {
            "input_tokens": 100,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 40,
        },
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": json.dumps(answer, ensure_ascii=False),
                    }
                ],
            }
        ],
    }


def test_schema_bilateral_substance_and_unique_citations(study):
    views = next(iter(dataset(study)["pairs"].values()))
    req = assessment_request("B", views, "AB")
    swapped = assessment_request("B", views, "BA")
    assert req["body"]["input"][0] == swapped["body"]["input"][0]
    assert req["body"]["text"] == swapped["body"]["text"]
    assert (
        json.loads(req["body"]["input"][1]["content"])["X"]
        == json.loads(swapped["body"]["input"][1]["content"])["Y"]
    )
    Draft202012Validator.check_schema(PAIR_SCHEMA)
    job = Job("participant", "B", "AB", req)

    def run(answer):
        return interpret(job, raw(answer, "r"), lambda a: check_pair(views, "AB", a))

    assert run(pair_answer())["status"] == "ready"
    for field, val in (
        ("y_excerpt_ids", []),
        ("x_excerpt_ids", ["I9999"]),
        ("basis", "wording_only"),
        ("favors", "Y_better"),
        ("explanation_zh", ""),
    ):
        answer = pair_answer()
        answer["key_differences"][0][field] = val
        assert run(answer)["reason"] == "citation_or_schema_fail"
    for field, val in (
        ("verdict", "A_better"),
        ("unregistered_field", 12),
        ("change_classification", "wording_only"),
    ):
        assert run({**pair_answer(), field: val})["reason"] == "citation_or_schema_fail"
    old = views["A"]
    old["text"] += " " + old["blocks"]["I0001"]
    assert run(pair_answer())["reason"] == "citation_or_schema_fail"


def test_cross_version_reference_is_not_accepted(study):
    data = dataset(study)
    code = next(
        c
        for c, k in key_for(study, data)["pairs"].items()
        if k["pair_kind"] == "real_revision"
    )
    pair = data["pairs"][code]
    short, long = sorted(pair, key=lambda side: len(pair[side]["blocks"]))
    extra = next(iter(pair[long]["blocks"].keys() - pair[short]["blocks"].keys()))
    answer = pair_answer()
    answer["remaining_gaps"][0]["x_excerpt_ids"] = [extra]
    with pytest.raises(ValueError, match="不存在"):
        check_pair(pair, short + long, answer)


@pytest.mark.parametrize(
    "x,y,verdict,conflict,partial",
    [
        ("X_better", "Y_better", "A", False, False),
        ("Y_better", "X_better", "B", False, False),
        ("X_better", "X_better", "indistinguishable", True, False),
        ("Y_better", "indistinguishable", "indistinguishable", False, True),
        ("indistinguishable", "indistinguishable", "indistinguishable", False, False),
    ],
)
def test_order_synthesis(x, y, verdict, conflict, partial):
    runs = {
        s: {"status": "ready", "value": {"verdict": v}, "response_id": s}
        for s, v in (("AB", x), ("BA", y))
    }
    result = combine("B", runs)
    assert (
        result["verdict"],
        result["order_contradiction"],
        result["one_sided_tie"],
    ) == (verdict, conflict, partial)
    runs["BA"]["response_id"] = "AB"
    assert combine("B", runs)["status"] == "NA"
    runs["AB"] = {"status": "NA", "reason": "recognized"}
    assert combine("B", runs)["reasons"] == {"AB": "recognized"}


def test_full_offline_workflow_and_blind_arms(study, monkeypatch):
    data = dataset(study)
    key = key_for(study, data)["pairs"]
    ballots, responses, calls = {}, [], []
    real_idx = 0
    for code in data["pairs"]:
        meta = key[code]
        s = meta["new_slot"]
        if meta["pair_kind"] == "real_revision":
            votes = (
                (s + "略好", s + "略好") if real_idx == 0 else ("无法区分", "无法区分")
            )
            real_idx += 1
            levels = (3.5, 3, 3, 3) if real_idx == 1 else (3, 4, 4, 3)
            pair_votes = (
                ("X_better", "X_better") if real_idx == 1 else ("Y_better", "X_better")
            )
        elif meta["pair_kind"] == "paraphrase_null":
            votes = ("无法区分", "无法区分")
            levels = (3, 3, 4, 3)
            pair_votes = (
                ("X_better", "Y_better") if s == "A" else ("Y_better", "X_better")
            )
        else:
            votes = ("无法区分", "无法区分")
            levels = (2.5, 3.5, 3, 3)
            pair_votes = ("indistinguishable", "indistinguishable")
        ballots[code] = votes
        responses.extend(
            [
                single_answer(),
                single_answer(levels),
                *(pair_answer(v) for v in pair_votes),
            ]
        )
    answers = iter(responses)

    def respond(method, path, wire, *, idempotency):
        calls.append((wire, idempotency))
        return raw(next(answers), f"receipt-{len(calls)}")

    monkeypatch.setattr(batch, "request", respond)
    run_arms(("A", "B"), False, study)
    assert not calls and ledger_for(study, data["study_id"])["slots"] == {}
    assert (
        read(study / "budget.json")["limit_usd"]
        == read(study / "request_plan.json")["budget_usd"]
        == "10"
    )
    with pytest.raises(ValueError, match="尚未齐备"):
        analysis.analyze(study)
    assert analysis.analyze(study, preview=True)["status"] == "awaiting_inputs"
    import_ballots(fill_ballots(study, ballots), study)
    run_arms(("A", "B"), True, study)
    run_arms(("A", "B"), True, study)
    assert len(calls) == len({x[1] for x in calls}) == 16
    i = next(
        i
        for i, k in enumerate(data["pairs"])
        if key[k]["pair_kind"] == "exact_same_null"
    )
    assert calls[i * 4][0] == calls[i * 4 + 1][0]
    s = analysis.analyze(study)
    assert s["status"] == "complete"
    p = s["by_kind"]["exact_same_null"]["A_buckets"]
    assert p["total_equal_with_nonzero_l1"] == 1 and p["l1_histogram"] == {1.0: 1}
    assert [
        s["by_kind"]["real_revision"]["A_buckets"]["by_abs_delta"][b]["papers"]
        for b in analysis.BUCKETS
    ] == [0, 1, 0, 1]
    assert (
        s["by_kind"]["paraphrase_null"]["A_buckets"]["by_abs_delta"]["1.0"]["outcomes"][
            "false_change"
        ]["count"]
        == 1
    )
    assert set(s["B_false_alarms"]) == {
        "paraphrase_null",
        "real_revision_gold_no_change",
    }
    assert s["B_false_alarms"]["paraphrase_null"]["favors_polished"]["rate"] == 1
    assert (
        s["B_false_alarms"]["real_revision_gold_no_change"]["any_direction"][
            "denominator"
        ]
        == 1
    )
    assert (
        s["by_kind"]["real_revision"]["all"]["B"]["order_contradiction"]["count"] == 1
    )
    assert all(
        t in (study / "report.md").read_text()
        for t in ("I0001", "检查假设所限定的范围", "仍需说明适用条件")
    )


def test_missing_and_uncertain_charge_are_retained(study, monkeypatch):
    data = dataset(study)
    jobs = list(jobs_for(data, ("A", "B")))

    def disconnected(*args, **kwargs):
        raise RuntimeError("connection interrupted")

    first = execute(study, data["study_id"], jobs[0], lambda a: a, send=disconnected)
    assert first["reason"] == "api_error"
    monkeypatch.setattr(
        batch,
        "request",
        lambda *args, **kwargs: raw(
            {**single_answer(), "recognized": True, "exclusion_reason_zh": "认出稿件"},
            "rid1",
        ),
    )
    assert execute(study, data["study_id"], jobs[0], lambda a: a) == first
    execute(study, data["study_id"], jobs[1], lambda a: a)
    for j, flag in [(2, "unusable"), (3, "recognized")]:
        response = raw(
            {**pair_answer(), flag: True, "exclusion_reason_zh": "弃选"}, str(j)
        )
        execute(
            study,
            data["study_id"],
            jobs[j],
            lambda a: a,
            send=lambda *args, response=response, **kwargs: response,
        )
    s = analysis.analyze(study, preview=True)
    r = next(r for r in s["pairs"] if r["code"] == jobs[0].code)
    assert r["A"]["reasons"] == {"A": "api_error", "B": "recognized"}
    assert r["B"]["reasons"] == {"AB": "unusable", "BA": "recognized"}
    stat = s["by_kind"][r["pair_kind"]]
    assert stat["A_buckets"]["unbinned"]["NA"] == 1
    assert stat["all"]["B"]["outcomes"]["NA"]["count"] == 1
    row = ledger_for(study, data["study_id"])["slots"][jobs[0].key]
    assert row["committed_usd"] == row["reserved_usd"]
    budget = read(study / "budget.json")
    budget["slots"][jobs[0].key]["committed_usd"] = "50"
    (study / "budget.json").write_text(json.dumps(budget))
    with pytest.raises(ValueError, match="预算"):
        execute(study, data["study_id"], jobs[4], lambda a: a)


def test_regrade_keeps_scores_out_of_requests(study, monkeypatch):
    calls = []

    def mock(method, path, wire, *, idempotency):
        body = json.loads(wire)
        calls.append((body["input"], idempotency))
        answer = single_answer((2.5, 3, 3, 3))
        if body["text"]["format"]["name"] == "fixed_evidence_regrade":
            answer = only_grades(answer)
        return raw(answer, str(len(calls)))

    monkeypatch.setattr(batch, "request", mock)
    run_regrade.run(False, study)
    assert not calls
    run_regrade.run(True, study)
    assert len(calls) == 6 * len(dataset(study)["pairs"])
    assert len({tag for _, tag in calls}) == len(calls)
    frozen = [
        (msg[0], json.loads(msg[1]["content"])["fixed_evidence"])
        for msg, _ in calls
        if "fixed_evidence" in json.loads(msg[1]["content"])
    ]
    assert len({x[0]["content"] for x in frozen}) == 1
    assert all(
        set(x[1]) == {"main_claim_zh", "support_roles", "excerpt_ids"} for x in frozen
    )
    assert all(
        r["state"] == "ready" for r in read(study / "budget.json")["slots"].values()
    )


def only_grades(selection):
    answer = {
        k: selection[k]
        for k in (
            "recognized",
            "unusable",
            "exclusion_reason_zh",
            "reservations_zh",
            "revisions",
        )
    }
    answer["judgments"] = {
        d: {k: v for k, v in j.items() if k != "excerpt_ids"}
        for d, j in selection["judgments"].items()
    }
    return answer


def test_regrade_schema_and_fixed_evidence(study):
    view = next(iter(dataset(study)["pairs"].values()))["A"]
    initial = single_answer()
    initial["main_claim_zh"] = "只在「既定预算」下成立。"
    initial["judgments"]["support"]["excerpt_ids"] = [2, 1]
    initial["support_roles"] = {"scope": [2], "results": [1]}
    selection = run_regrade.selected(view, initial)
    job = Job(
        "p",
        "regrade",
        "judge",
        run_regrade.frozen_request(view, selection["evidence_pack"]),
    )
    schema = job.req["body"]["text"]["format"]["schema"]
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    answer = only_grades(single_answer((3.5, 3, 3, 3)))
    assert validator.is_valid(answer) and not validator.is_valid(initial)
    assert not validator.is_valid({**answer, "main_claim_zh": "重复原主张"})
    from copy import deepcopy

    bad = deepcopy(answer)
    bad["judgments"]["advance"]["excerpt_ids"] = [2]
    assert not validator.is_valid(bad)

    def check(a):
        return run_regrade.regraded(view, selection, a)

    result = interpret(job, raw(answer, "independent"), check)["value"]
    assert result["main_claim_zh"] == initial["main_claim_zh"]
    assert result["items"]["advance"]["score"] == 3.5
    assert [c["block"] for c in result["items"]["support"]["citations"]] == [
        "I0002",
        "I0001",
    ]
    answer["judgments"]["advance"]["half_step_zh"] = ""
    assert (
        interpret(job, raw(answer, "bad"), check)["reason"] == "citation_or_schema_fail"
    )
    # The product gate still checks the roles put back into the locked selections.
    selection["evidence_pack"]["support_roles"]["scope"] = [3]
    assert (
        interpret(job, raw(only_grades(initial), "bad-roles"), check)["status"] == "NA"
    )


def test_redaction_reports_all_affected_blocks_before_sealing(tmp_path):
    (tmp_path / "input.txt").write_text(
        "See [URL] for the public comparison. The bounds concern [redacted] items. The proof uses a fixed budget."
    )
    row = {
        "pair_id": "pair",
        "paper_id": "paper",
        "pair_kind": "exact_same_null",
        "paper_type": "method",
        "format": "txt",
        "old_source": "input.txt",
        "new_source": "input.txt",
    }
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(json.dumps(row))
    with pytest.raises(ValueError) as err:
        prepare_pilot(manifest, tmp_path)
    assert all(
        x in str(err.value)
        for x in ("input.txt", "I0001", "I0002", "[URL]", "[redacted]", "bounds")
    )
    assert not any(
        (tmp_path / n).exists()
        for n in ("prepared.json", "blind_key.json", "request_plan.json")
    )


def test_instructions_cover_one_sided_additions_and_tied_ballots():
    assert "缺失侧须引用最相关的核心主张句或相邻上下文编号" in PAIR_PROMPT
    assert all(
        x in GUIDE
        for x in (
            "①",
            "②",
            "③",
            "④",
            "dimension 必须同时填入 changed_dims",
            "即使判“无法区分”",
        )
    )


def test_all_entry_points_isolate_work(study, tmp_path_factory, monkeypatch):
    other = tmp_path_factory.mktemp("independent-batch")
    for src in [study / "manifest.jsonl", *study.glob("*.txt")]:
        (other / src.name).write_bytes(src.read_bytes())

    def cli(name, *argv):
        monkeypatch.setattr(sys, "argv", [name, "--work", str(other), *map(str, argv)])
        runpy.run_path(str(HERE / (name + ".py")), run_name="__main__")

    monkeypatch.syspath_prepend(str(HERE))
    cli("prepare_pilot")
    cli("export_blind_pack")
    cli("run_pilot", "--dry-run", "--budget-usd", "7")
    for name in ("run_single_diff", "run_pairwise_swap", "run_regrade"):
        cli(name, "--dry-run")
    rows = dataset(other)["pairs"]
    cli(
        "import_human",
        *fill_ballots(other, dict.fromkeys(rows, ("无法区分", "无法区分"))),
    )
    cli("analyze_pilot", "--preview")
    run_arms(("A", "B"), False, study)
    assert (
        read(other / "blind_key.json")["seed"] != read(study / "blind_key.json")["seed"]
    )
    assert not set(rows).intersection(dataset(study)["pairs"])
    for folder, cap in ((other, "7"), (study, "10")):
        assert read(folder / "budget.json") == {
            "study_id": dataset(folder)["study_id"],
            "limit_usd": cap,
            "slots": {},
        }
        assert read(folder / "request_plan.json")["budget_usd"] == cap
        assert not (folder / "receipts").exists()
    with pytest.raises(ValueError, match="上限"):
        cli("run_pilot", "--dry-run", "--budget-usd", "8")
    assert (other / "report.md").exists() and not (study / "report.md").exists()


def test_report_prefers_result_then_replays_matching_raw(study):
    data = dataset(study)
    jobs = list(jobs_for(data, ("A",)))
    run_arms(("A",), False, study)
    job = jobs[0]
    view = data["pairs"][job.code][job.slot]
    answer = single_answer((3.5, 3, 3, 3))
    execute(
        study,
        data["study_id"],
        job,
        lambda ans: check_single(view, ans),
        send=lambda *a, **kw: raw(answer, "one"),
    )
    slot = study / "receipts" / job.key
    original_raw = (slot / "raw.json").read_bytes()
    (slot / "raw.json").write_text("result already has both explanations")
    analysis.analyze(study, preview=True)
    assert "已给出预算但仍缺边界。" in (study / "report.md").read_text()
    (slot / "raw.json").write_bytes(original_raw)
    legacy = read(slot / "result.json")
    for item in legacy["value"]["items"].values():
        del item["reason_zh"], item["half_step_zh"]
    (slot / "result.json").write_text(json.dumps(legacy))
    ledger = read(study / "budget.json")
    ledger["slots"][job.key]["result_sha256"] = fingerprint(legacy)
    (study / "budget.json").write_text(json.dumps(ledger))
    analysis.analyze(study, preview=True)
    assert (
        "评分理由 原句支持结论｜半分理由 已给出预算但仍缺边界。"
        in (study / "report.md").read_text()
    )
    assert (
        read(slot / "result.json") == legacy and read(study / "budget.json") == ledger
    )
    (slot / "result.json").unlink()
    analysis.analyze(study, preview=True)
    assert (
        "评分理由 原句支持结论｜半分理由 已给出预算但仍缺边界。"
        in (study / "report.md").read_text()
    )
    assert not (slot / "result.json").exists()
    (slot / "result.json").write_text(json.dumps(legacy))
    (slot / "raw.json").write_text(json.dumps(raw(answer, "different-response")))
    with pytest.raises(ValueError, match="原始回执与评分槽位不符"):
        analysis.analyze(study, preview=True)


def test_archived_smoke_read_only_when_present(tmp_path):
    if not (WORK / "request_plan.json").is_file():
        pytest.skip("本机没有旧冒烟归档；独立的旧回执格式测试仍会运行")
    from .common import SMOKE_PROTOCOL

    if (
        fingerprint(read(WORK / "request_plan.json")["protocol_sha256"])
        != SMOKE_PROTOCOL
    ):
        pytest.skip("本机默认目录对应其他批次")
    tracked = [
        WORK / "budget.json",
        WORK / "request_plan.json",
        *sorted((WORK / "receipts").rglob("*.json")),
    ]

    def snapshot():
        return [
            (p.stat().st_mtime_ns, sha256(p.read_bytes()).digest()) for p in tracked
        ]

    before = snapshot()
    summary = analysis.analyze(WORK, preview=True, output_dir=tmp_path)
    assert (
        summary["papers"] == 3
        and summary["budget"]["slots_reserved_or_attempted"] == 12
    )
    assert summary["budget"]["cap_usd"] == "50" and snapshot() == before
    reasons = [
        v["half_step_zh"]
        for row in summary["pairs"]
        for s in row["A"]["slots"].values()
        if s["status"] == "ready"
        for v in s["value"]["items"].values()
        if v["score"] % 1
    ]
    assert reasons and all(r in (tmp_path / "report.md").read_text() for r in reasons)
