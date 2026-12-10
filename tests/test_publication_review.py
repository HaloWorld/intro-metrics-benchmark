"""Offline product contract, original sample reports and isolated Batch entry point."""

import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator, ValidationError

from examples.publication_review.reproduce import SAMPLES, sample
from publication_review import SCHEMA_PATH, review, validate
from publication_review.__main__ import main
from publication_review.model import AXES, INTRO, LEVELS, Evidence, EvidenceError
from publication_review.render import html_report, markdown
from publication_review.source import markdown as read_md
from publication_review.source import mask, prepare

ROOT = Path(__file__).resolve().parents[1]

INTRO_TEXT = "We present a listening test for speech quality under unseen recording conditions. Matched judgments are compared with the strongest existing speech metric."
PAPER = {
    "introduction": INTRO_TEXT,
    "body": [
        {
            "section": "Methods",
            "text": "A matched budget controls the total number of evaluations for each comparator.",
        },
        {
            "section": "Results",
            "text": "The broad transfer claim was tested on a single recording environment.",
        },
        {
            "section": "Discussion",
            "text": "Seed variation is described in a separate supplementary document.",
        },
    ],
}


def answers():
    one = {
        "excerpt_ids": [1],
        "reason_zh": "引言写明了对象和测量。",
        "half_step_zh": "",
        "level": 2,
    }
    v1 = {
        "main_claim_zh": "听众能独立校验评测结果。",
        "listed_order_tiebreak": False,
        "recognized": False,
        "unusable": False,
        "exclusion_reason_zh": "",
        "reservations_zh": {k: "还需限定测量范围。" for k in INTRO},
        "judgments": {k: deepcopy(one) for k in INTRO},
        "support_roles": {"scope": [1], "results": [1]},
        "paper_type": "resource",
        "revisions": {k: "写明录音条件和对照指标。" for k in INTRO},
    }
    claims = {
        "status": "ready",
        "claims": [
            {
                "claim": "跨录音环境比较。",
                "block": "I0001",
                "quote": "listening test for speech quality",
            }
        ],
    }
    seq = [
        ("high", "B0002", "tested on a single recording environment"),
        ("minor", "B0001", "A matched budget"),
        ("clear", "B0001", "for each comparator"),
        ("external", "B0003", "in a separate supplementary document"),
    ]
    body = {
        "status": "ready",
        "items": {
            a: [
                {
                    "level": v,
                    "question": "适用范围覆盖哪些条件？",
                    "action": "核对论文中定义的条件。",
                    "references": [{"block": b, "quote": q}],
                }
            ]
            for a, (v, b, q) in zip(AXES, seq)
        },
    }
    return {"v1": v1, "claims": claims, "risks": body}


def fake_transport(replies, requests):
    def run(batch, cache):
        assert len(batch) == 1
        req = batch[0]
        wire = req["body"]
        stage = wire["text"]["format"]["name"].removeprefix("publication_")
        requests.append((stage, json.loads(wire["input"][1]["content"])))
        assert (
            wire["model"] == "gpt-6.2-sol"
            and wire["reasoning"] == {"effort": "medium"}
            and req["url"] == "/v1/responses"
        )
        Draft202012Validator(wire["text"]["format"]["schema"]).validate(replies[stage])
        key = req["custom_id"]
        return {
            key: {
                "fingerprint": key,
                "model": wire["model"],
                "route": "Batch",
                "response_id": "resp_fixture",
                "status": "completed",
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 10,
                    "cached_input_tokens": 5,
                    "cache_write_tokens": 0,
                },
                "answer": replies[stage],
            }
        }

    return run


def test_public_entry_and_local_receipt_replay(tmp_path):
    requests = []
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(answers(), requests),
    ):
        a = review(PAPER, transport="batch", cache=tmp_path)
        b = review(PAPER, mode="full", transport="batch", cache=tmp_path)
    assert [k for k, _ in requests] == ["v1", "claims", "risks"]
    assert a["source_id"] == b["source_id"]
    assert a["intro"] == b["intro"] and a["intro"]["total"] == 8
    assert a["body"]["status"] == "not_requested" and b["body"]["status"] == "ready"
    assert a["intro"]["mechanism_tip"] and list(requests[0][1]) == ["introduction"]
    assert set(requests[-1][1]) == {
        "introduction",
        "body",
        "claims",
    } and "score" not in json.dumps(requests[-1][1])
    assert len(b["quality"]["billing"]["receipts"]) == 3
    assert (
        b["quality"]["billing"]["receipts"][0]["origin"] == "cache"
        and b["quality"]["billing"]["new_input_tokens"] == 200
    )
    with patch("publication_review.reader.batch.run", side_effect=AssertionError):
        c = review(PAPER, mode="full", transport="batch", cache=tmp_path, offline=True)
    assert c["body"] == b["body"] and c["intro"] == b["intro"]
    assert (
        c["quality"]["billing"]["new_usd"] == "0"
        and c["quality"]["billing"]["new_output_tokens"] == 0
    )
    assert all(x in markdown(c) and x in html_report(c) for x in LEVELS.values())


def test_cli_with_only_an_introduction(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PUBLICATION_REVIEW_CACHE", str(tmp_path / "cache"))
    Path("intro.txt").write_text(INTRO_TEXT)
    out = Path("publication-review-report")
    with patch(
        "publication_review.reader.Reader.read", return_value=answers()["v1"]
    ) as read:
        assert main(["intro.txt"]) == 2
        error = capsys.readouterr()
        assert not error.out and "--intro-only" in error.err
        read.assert_not_called()
        assert not out.exists()

        assert main(["intro.txt", "--intro-only"]) == 0
        output = capsys.readouterr()
        assert output.out.strip() == str(out / "report.html")
        assert output.err.splitlines() == ["读取稿件", "检查并编号原文", "评估引言", "写入报告"]
        assert "\r" not in output.err and "\x1b" not in output.err
        assert (out / "report.html").is_file()
        intro = json.loads((out / "report.json").read_bytes())
        assert intro["mode"] == "intro" and intro["body"]["status"] == "not_requested"

        Path("excerpt.md").write_text("# Introduction\n" + INTRO_TEXT)
        assert main(["excerpt.md", "--quiet"]) == 1
        partial = json.loads((out / "report.json").read_bytes())
        assert partial["mode"] == "full" and partial["intro"]["status"] == "ready"
        assert partial["body"]["status"] == "withheld"
        assert (
            capsys.readouterr().err.strip() == f"body 缺测。{partial['body']['reason']}"
        )


def test_terminal_progress_keeps_colored_history_when_interrupted(monkeypatch):
    from io import StringIO
    from threading import Event

    from publication_review.progress import cli_progress

    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    redrawn = Event()

    class Terminal(StringIO):
        def isatty(self):
            return True

        def write(self, value):
            if "核查正文" in value and "核查正文" in self.getvalue():
                redrawn.set()
            return super().write(value)

    stream = Terminal()
    with pytest.raises(KeyboardInterrupt):
        with cli_progress(stream) as progress:
            progress.start("读取稿件")
            progress.start("核查正文")
            assert redrawn.wait(2)
            raise KeyboardInterrupt
    history = [row.split("\r\033[2K")[-1] for row in stream.getvalue().split("\n") if row]
    assert len(history) == 2 and "\033[32m✓ 完成\033[0m  读取稿件" in history[0]
    assert "\033[33m! 中断\033[0m  核查正文" in history[1]
    frames = [s for s in stream.getvalue().split("\r\033[2K") if "进行中" in s and "核查正文" in s]
    assert len(frames) >= 2 and frames[0] != frames[1] and "\033[36m" in frames[0]


def test_terminal_progress_reports_withheld_and_write_errors(tmp_path, monkeypatch):
    import sys
    from io import StringIO

    class Terminal(StringIO):
        def isatty(self):
            return True

    stream = Terminal()
    monkeypatch.setattr(sys, "stderr", stream)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("PUBLICATION_REVIEW_CACHE", str(tmp_path / "cache"))
    doc = tmp_path / "intro.txt"
    doc.write_text(INTRO_TEXT)
    reply = answers()["v1"]
    reply["unusable"] = True
    with patch("publication_review.reader.Reader.read", return_value=reply):
        assert main([str(doc), "--intro-only", "-o", str(tmp_path / "out")]) == 1
    history = [row.split("\r\033[2K")[-1] for row in stream.getvalue().split("\n")]
    assert any("\033[33m! 缺测\033[0m  评估引言" in row for row in history)
    assert any("\033[32m✓ 完成\033[0m  写入报告" in row for row in history)
    assert not any("✓ 完成\033[0m  评估引言" in row for row in history)
    stream.seek(0)
    stream.truncate()
    with patch("publication_review.reader.Reader.read", return_value=answers()["v1"]):
        assert main([str(doc), "--intro-only", "-o", str(doc)]) == 2
    assert "\033[31m× 失败\033[0m  写入报告" in stream.getvalue()

    monkeypatch.setenv("NO_COLOR", "1")
    stream.seek(0)
    stream.truncate()
    with patch("publication_review.reader.Reader.read", return_value=answers()["v1"]):
        assert main([str(doc), "--intro-only", "-o", str(tmp_path / "out")]) == 0
    plain = stream.getvalue()
    assert "✓ 完成  写入报告" in plain and "进行中" in plain
    assert "\033[36m" not in plain and "\033[32m" not in plain


def test_terminal_tracks_both_parallel_stages(monkeypatch):
    import re
    from io import StringIO

    from publication_review.progress import cli_progress

    class Terminal(StringIO):
        def isatty(self):
            return True

    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("NO_COLOR", "1")
    terminal = Terminal()
    with cli_progress(terminal) as score:
        body = score.branch()
        score.start("评估引言")
        body.start("提取引言承诺")
        assert re.search(r"进行中  评估引言[^\n]+\n. 进行中  提取引言承诺", terminal.getvalue())
        body.start("核查正文")
        score.finish("withheld")
        body.finish("done")
    output = terminal.getvalue()
    for line in ("✓ 完成  提取引言承诺", "! 缺测  评估引言", "✓ 完成  核查正文"):
        assert output.count(line) == 1
    assert "✓ 完成  评估引言" not in output


def test_split_sentence_uses_verbatim_source_and_replays_old_selections(tmp_path):
    from publication_review.model import sha
    from publication_review.reader import Reader

    first = " ".join(f"Term{i}" for i in range(42))
    sentence = first + "\n  D."
    paper = dict(PAPER, introduction=INTRO_TEXT + " " + sentence + " Both bounds use D.")
    source = prepare(paper, "full")
    assert source.original_excerpts["I0003"] == first
    assert source.original_excerpts["I0004"] == "D."
    assert source.intro["I0003"] == sentence and "I0004" not in source.intro
    assert source.intro["I0005"] == "Both bounds use D."

    replies, requests = answers(), []
    replies["v1"]["judgments"]["advance"]["excerpt_ids"] = [3]
    with patch(
        "publication_review.reader.batch.run", side_effect=fake_transport(replies, requests)
    ):
        fresh = review(paper, mode="full", transport="batch", cache=tmp_path / "fresh")
    assert fresh["intro"]["total"] == 8 and fresh["body"]["status"] == "ready"
    assert [p["introduction"] for _, p in requests] == [source.intro] * 3
    quote = fresh["intro"]["items"]["advance"]["citations"][0]
    assert (quote["quote"], quote["start"], quote["end"], quote["source_sha256"]) == (
        sentence, 0, len(sentence), sha(sentence)
    )

    replies["v1"]["judgments"]["advance"]["excerpt_ids"] = [3, 4]
    replies["v1"]["judgments"]["support"]["excerpt_ids"] = [5, 4, 3]
    replies["v1"]["support_roles"] = {"scope": [3, 2], "results": [1]}
    claim = replies["claims"]["claims"][0]
    claim.update(block="I0003", quote="Term40 Term41")
    legacy = tmp_path / "legacy"
    reader = Reader(legacy, "batch")
    old_payload = {"introduction": source.original_excerpts}
    with patch(
        "publication_review.reader.batch.run", side_effect=fake_transport(replies, [])
    ):
        reader.read("v1", old_payload)
        reader.read("claims", old_payload)
        reader.read("risks", {
            **old_payload, "claims": [claim], "body": requests[-1][1]["body"],
        })
    cached = review(paper, mode="full", cache=legacy, offline=True)
    assert cached["intro"]["total"] == fresh["intro"]["total"]
    assert cached["intro"]["items"]["advance"]["citations"] == [quote]
    assert [c["quote"] for c in cached["intro"]["items"]["support"]["citations"]] == [
        "Both bounds use D.", sentence
    ]
    assert cached["body"]["status"] == "ready"
    target = cached["body"]["targets"][0]["citation"]
    assert target["source_sha256"] == quote["source_sha256"]
    assert sentence[target["start"]:target["end"]] == claim["quote"]
    assert cached["quality"]["citations"]["failed"] == 0
    assert cached["quality"]["billing"]["new_usd"] == "0"
    assert [r["origin"] for r in cached["quality"]["billing"]["receipts"]] == ["cache"] * 3


@pytest.mark.parametrize("case", ["tail_only", "repeated_sentence", "invalid_role"])
def test_ambiguous_or_invalid_old_evidence_stays_withheld(tmp_path, case):
    from publication_review.reader import Reader

    sentence = " ".join(f"Term{i}" for i in range(42)) + " D."
    other = sentence if case == "repeated_sentence" else "Both bounds use D."
    paper = {"introduction": sentence + " " + other}
    source = prepare(paper, "intro")
    replies = answers()
    for judgment in replies["v1"]["judgments"].values():
        judgment["excerpt_ids"] = [2] if case == "tail_only" else [1, 2]
    if case == "invalid_role":
        replies["v1"]["support_roles"]["results"] = [3]
    with patch("publication_review.reader.batch.run", side_effect=fake_transport(replies, [])):
        Reader(tmp_path, "batch").read("v1", {"introduction": source.original_excerpts})
    result = review(paper, cache=tmp_path, offline=True)
    assert result["intro"]["status"] == "withheld" and result["intro"]["total"] is None
    expected = {
        "tail_only": "没有选中同一句的前半段 I0001",
        "repeated_sentence": "相同原文还见于 I0003",
        "invalid_role": "位置无效",
    }
    assert expected[case] in result["intro"]["reason"]


def test_latex_full_report_matches_structured_input(tmp_path):
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(answers(), []),
    ):
        expected = review(PAPER, mode="full", transport="batch", cache=tmp_path)
    # Identical scientific text must be eligible for the same evidence and receipts.
    tex = tmp_path / "main.tex"
    tex.write_text(
        r"\author{Test Author}\section{Introduction}"
        + INTRO_TEXT
        + "\n"
        + "\n".join(
            r"\section{" + row["section"] + "}" + row["text"] for row in PAPER["body"]
        )
    )
    actual = review(tex, mode="full", transport="batch", cache=tmp_path, offline=True)
    assert all(actual[k] == expected[k] for k in ("source_id", "intro", "body"))
    assert actual["intro"]["total"] == 8 and actual["body"]["status"] == "ready"
    assert actual["quality"]["citations"] == expected["quality"]["citations"]
    assert actual["quality"]["billing"]["new_usd"] == "0"
    assert all(r["origin"] == "cache" for r in actual["quality"]["billing"]["receipts"])


def test_body_errors_do_not_change_intro_and_intro_abstention_does_not_drive_risks(
    tmp_path,
):
    requests = []
    reply = answers()
    reply["risks"]["items"]["rigor"][0]["references"][0]["quote"] = (
        "words not present in manuscript"
    )
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(reply, requests),
    ):
        got = review(PAPER, mode="full", transport="batch", cache=tmp_path / "bad-body")
    assert (
        got["intro"]["total"] == 8
        and got["body"]["status"] == "withheld"
        and got["quality"]["citations"]["failed"] == 1
    )
    reply = answers()
    reply["v1"]["recognized"] = True
    reply["v1"]["exclusion_reason_zh"] = "读者认出稿件。"
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(reply, []),
    ):
        got = review(
            PAPER, mode="full", transport="batch", cache=tmp_path / "recognition"
        )
    assert got["intro"]["total"] is None and got["body"]["status"] == "ready"


def duplicate_citation_case(*, within_block=False):
    paper, replies = deepcopy(PAPER), answers()
    repeated = "during the listening session"
    paper["body"][0]["text"] += f" The assessor stayed silent {repeated}."
    paper["body"][1]["text"] += f" Only one environment was available {repeated}."
    if within_block:
        paper["body"][0]["text"] += f" The microphone was calibrated {repeated}."
        paper["body"][1]["text"] += f" The room stayed quiet {repeated}."
    finding = replies["risks"]["items"]["robustness"][0]
    finding["references"].append({"block": "B0002", "quote": repeated})
    return paper, replies


def test_unique_local_occurrence_is_extended_on_first_read_and_replay(tmp_path):
    from publication_review.model import sha

    paper, replies = duplicate_citation_case()
    raw = replies["risks"]["items"]["robustness"][0]["references"][-1]
    paper["body"].append({"section": "Results", "text": "Nothing else changed " + raw["quote"] + "."})
    requests, stages = [], []
    with patch(
        "publication_review.reader.batch.run", side_effect=fake_transport(replies, requests)
    ):
        fresh = review(paper, mode="full", cache=tmp_path, transport="batch", progress=stages.append)
    assert [s for s, _ in requests] == ["v1", "claims", "risks"]
    assert fresh["body"]["status"] == "ready" and fresh["quality"]["citations"]["failed"] == 0
    assert "已用同段原文补全 1 处短引" in stages
    cite = fresh["body"]["items"]["robustness"][0]["citations"][-1]
    blocks = prepare(paper, "full").body
    text = blocks[raw["block"]]
    assert cite["block"] == raw["block"] and cite["source_sha256"] == sha(text)
    assert text[cite["start"]:cite["end"]] == cite["quote"] == "Only one environment was available during the listening session."
    assert sum(cite["quote"] in b for b in blocks.values()) == 1
    notes = " ".join(fresh["quality"]["body"]["notes"])
    assert all(word in notes for word in (raw["quote"], "B0001", "B0002", "B0004"))

    with patch("publication_review.reader.Reader.submit", side_effect=AssertionError):
        cached = review(paper, mode="full", cache=tmp_path, offline=True)
    assert cached["intro"] == fresh["intro"] and cached["body"] == fresh["body"]
    assert cached["quality"]["billing"]["new_usd"] == "0"
    assert len(list((tmp_path / "answers").glob("*/receipt.json"))) == 3


def test_body_diagnostics_list_all_bad_references_in_cli_and_reports(tmp_path, monkeypatch, capsys):
    paper, replies = duplicate_citation_case(within_block=True)
    refs = replies["risks"]["items"]
    refs["robustness"][0]["references"].append({"block": "B0002", "quote": "A matched budget"})
    refs["rigor"][0]["references"] = [{"block": "B9999", "quote": "missing block"}]
    refs["promise_match"][0]["references"] = [{"block": "B0003", "quote": "a <V3> claim never written"}]
    with patch("publication_review.reader.batch.run", side_effect=fake_transport(replies, [])):
        r = review(paper, mode="full", cache=tmp_path, transport="batch")
    issues = r["quality"]["citations"]["issues"]
    assert len(issues) == r["quality"]["citations"]["failed"] == 4
    assert "B0002" in issues[0] and "至少出现两次" in issues[0] and "字符起点" in issues[0]
    assert all(s in issues[1] for s in ("B0002", "A matched budget", "找不到逐字匹配", "B0001"))
    assert "B9999" in issues[2] and "编号不存在" in issues[2]
    assert "a <V3> claim never written" in issues[3] and "找不到逐字匹配" in issues[3]
    assert all(issue in r["body"]["reason"] for issue in issues)
    assert "重跑原命令" not in r["body"]["reason"]
    assert r["intro"]["total"] == 8

    doc = tmp_path / "paper.json"
    doc.write_text(json.dumps(paper))
    out = tmp_path / "report"
    monkeypatch.setenv("PUBLICATION_REVIEW_CACHE", str(tmp_path))
    with patch("publication_review.reader.Reader.submit", side_effect=AssertionError):
        assert main([str(doc), "-q", "-o", str(out)]) == 1
    printed = capsys.readouterr()
    assert printed.out.strip() == str(out / "report.html")
    assert all(issue in printed.err for issue in issues)
    for name in ("report.html", "report.md"):
        page = (out / name).read_text()
        assert all(s in page for s in ("4 处引文", "B9999", "a &lt;V3&gt; claim never written"))


def test_source_context_keeps_unique_anchor_and_stops_at_redactions():
    blocks = {"B0001": "First trial. Repeat.", "B0002": "Other trial. Repeat."}
    cite = Evidence().locate(blocks, "B0001", "Repeat", expand=True)
    assert cite["quote"] in blocks["B0001"] and cite["quote"] not in blocks["B0002"]
    assert "Repeat" in cite["quote"]
    with pytest.raises(EvidenceError, match="B0002"):
        Evidence().locate({"B0001": "[redacted] Repeat.", "B0002": "Other. Repeat."},
                          "B0001", "Repeat", expand=True)
    with pytest.raises(EvidenceError, match="至少出现两次"):
        Evidence().locate({"B0001": "aaaa"}, "B0001", "aaa", expand=True)
    with pytest.raises(EvidenceError, match="脱敏替换符"):
        Evidence().locate({"B0001": "See [URL]."}, "B0001", "URL", expand=True)


def test_old_mixed_reselection_receipt_can_complete_offline(tmp_path):
    from publication_review.citations import quote_choices
    from publication_review.reader import Reader

    paper, replies = duplicate_citation_case()
    repeated = "during the listening session"
    paper["body"][0]["text"] += f" The lights stayed on {repeated}."
    findings = replies["risks"]["items"]
    findings["rigor"][0]["references"][0]["quote"] = repeated
    with patch("publication_review.reader.batch.run", side_effect=fake_transport(replies, [])):
        first = review(paper, mode="full", cache=tmp_path, transport="batch")
    assert first["quality"]["citations"]["failed"] == 1

    blocks = prepare(paper, "full").body
    old_tasks = [
        {"id": f"R{i}", "block": block, "finding": findings[axis][0]["question"],
         "choices": quote_choices(blocks, block, repeated), "original_quote": repeated}
        for i, (axis, block) in enumerate([("robustness", "B0002"), ("rigor", "B0001")], 1)
    ]
    with patch("publication_review.reader.batch.run", side_effect=fake_transport(
        {"risk_citations": {"R1": 0, "R2": 1}}, []
    )):
        Reader(tmp_path, "batch").read("risk_citations", {"references": old_tasks})
    with patch("publication_review.reader.Reader.submit", side_effect=AssertionError):
        cached = review(paper, mode="full", cache=tmp_path, offline=True)
    assert cached["body"]["status"] == "ready" and cached["quality"]["citations"]["failed"] == 0
    assert cached["quality"]["billing"]["new_usd"] == "0"
    assert cached["body"]["items"]["rigor"][0]["citations"][0]["quote"] == old_tasks[1]["choices"][0]


def test_reselects_only_failed_body_reference_and_preserves_original_receipts(
    tmp_path, monkeypatch
):
    paper, replies = duplicate_citation_case(within_block=True)
    requests = []
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(replies, requests),
    ):
        original = review(paper, mode="full", transport="batch", cache=tmp_path)
    assert original["body"]["status"] == "withheld"
    assert "重跑原命令" in original["body"]["reason"]
    assert [stage for stage, _ in requests] == ["v1", "claims", "risks"]
    paths = list((tmp_path / "answers").glob("*/receipt.json"))
    snapshots = {path: path.read_bytes() for path in paths}
    assert len(snapshots) == 3
    with patch("publication_review.reader.Reader.submit", side_effect=AssertionError):
        pending = review(paper, mode="full", cache=tmp_path, offline=True)
    assert pending["body"]["status"] == "withheld"
    assert pending["quality"]["billing"]["new_usd"] == "0"
    requests.clear()
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport({"risk_citations": {"R1": 1}}, requests),
    ):
        recovered = review(paper, mode="full", transport="batch", cache=tmp_path)
    assert [k for k, _ in requests] == ["risk_citations"]
    [task] = requests[0][1]["references"]
    assert (
        task["block"] == "B0002"
        and task["original_quote"] == "during the listening session"
    )
    source = prepare(paper, "full")
    for choice in task["choices"]:
        assert task["original_quote"] in choice
        Evidence().locate(source.body, "B0002", choice)
    assert INTRO_TEXT not in str(requests) and "assessor stayed silent" not in str(
        requests
    )
    assert all(path.read_bytes() == raw for path, raw in snapshots.items())
    assert (
        original["intro"] == recovered["intro"]
        and recovered["body"]["status"] == "ready"
    )
    assert recovered["quality"]["citations"]["failed"] == 0
    for axis, findings in recovered["body"]["items"].items():
        f, expected = findings[0], replies["risks"]["items"][axis][0]
        assert all(f[k] == expected[k] for k in ("level", "question", "action"))
        original_ref = expected["references"][0]
        assert f["citations"][0] == Evidence().locate(
            source.body, original_ref["block"], original_ref["quote"]
        )
    assert (
        recovered["body"]["items"]["robustness"][0]["citations"][1]["quote"]
        == task["choices"][0]
    )
    costs = recovered["quality"]["billing"]
    assert [r["origin"] for r in costs["receipts"]] == ["cache", "cache", "batch"]
    assert (
        costs["new_usd"] == costs["receipts"][-1]["usd"]
        and costs["new_input_tokens"] == 100
    )
    original_risk = original["quality"]["billing"]["receipts"][-1]["request_sha256"]
    assert original_risk in str(recovered["quality"]["body"]["notes"])

    doc = tmp_path / "test.json"
    doc.write_text(json.dumps(paper))
    out = tmp_path / "recovered"
    monkeypatch.setenv("PUBLICATION_REVIEW_CACHE", str(tmp_path))
    with patch("publication_review.reader.Reader.submit", side_effect=AssertionError):
        assert main([str(doc), "--out", str(out)]) == 0
        replay = json.loads((out / "report.json").read_bytes())
        assert replay["mode"] == "full"
        assert (
            replay["intro"] == recovered["intro"]
            and replay["body"] == recovered["body"]
        )
        assert replay["quality"]["billing"]["new_usd"] == "0"
        assert (
            review(paper, mode="full", offline=True, cache=tmp_path)["body"]
            == recovered["body"]
        )


def test_cached_abstention_is_atomic_and_revised_body_gets_a_fresh_read(tmp_path):
    paper, replies = duplicate_citation_case(within_block=True)
    replies["risks"]["items"]["rigor"][0]["references"][0]["quote"] = (
        "during the listening session"
    )
    requests = []
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(replies, requests),
    ):
        original = review(paper, mode="full", transport="batch", cache=tmp_path)
    requests.clear()
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport({"risk_citations": {"R1": 1, "R2": 0}}, requests),
    ):
        got = review(paper, mode="full", transport="batch", cache=tmp_path)
    assert len(requests) == 1 and [
        r["block"] for r in requests[0][1]["references"]
    ] == ["B0002", "B0001"]
    assert got["body"]["status"] == "withheld" and got["body"]["items"] is None
    assert "未获读者确认" in got["body"]["reason"] and got["intro"] == original["intro"]
    with patch("publication_review.reader.Reader.submit", side_effect=AssertionError):
        replay = review(paper, mode="full", cache=tmp_path)
        assert (
            replay["body"] == got["body"]
            and replay["quality"]["billing"]["new_usd"] == "0"
        )
        empty = review(paper, mode="full", cache=tmp_path / "empty", offline=True)
        assert (
            empty["body"]["status"] == "withheld"
            and empty["quality"]["billing"]["new_usd"] == "0"
        )

    paper["body"][0]["text"] += " The revised manuscript includes another group."
    requests.clear()
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(replies, requests),
    ):
        changed = review(paper, mode="full", transport="batch", cache=tmp_path)
    assert [stage for stage, _ in requests] == ["risks"]
    assert (
        changed["body"]["status"] == "withheld"
        and changed["intro"] == original["intro"]
    )
    assert [r["origin"] for r in changed["quality"]["billing"]["receipts"]] == [
        "cache",
        "cache",
        "batch",
    ]


def test_no_reselection_when_citations_pass_or_there_is_no_safe_candidate(tmp_path):
    from publication_review.citations import quote_choices

    assert not quote_choices({"B1": "Repeated.", "B2": "Repeated."}, "B1", "Repeated")
    assert not quote_choices({"B1": "A [redacted] identity."}, "B1", "[redacted]")
    assert not quote_choices({"B1": "Some words."}, "B2", "words")
    assert quote_choices(
        {"B1": "A matched budget controls the run."}, "B1", "matched budgets"
    )
    with patch(
        "publication_review.reader.batch.run", side_effect=fake_transport(answers(), [])
    ):
        expected = review(PAPER, mode="full", transport="batch", cache=tmp_path)
    with patch("publication_review.reader.Reader.submit", side_effect=AssertionError):
        recovered = review(PAPER, mode="full", cache=tmp_path)
    assert (
        recovered["body"] == expected["body"]
        and recovered["quality"]["billing"]["new_usd"] == "0"
    )


def test_schema_rejects_body_scores_and_illegal_grades(tmp_path):
    Draft202012Validator.check_schema(json.loads(SCHEMA_PATH.read_text()))
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(answers(), []),
    ):
        r = review(PAPER, mode="full", transport="batch", cache=tmp_path)
    for key, bad in [
        ("grade", 2.25),
        ("total", 7),
        ("severity", "fatal"),
        ("body score", 42),
        ("mode", "intro"),
    ]:
        out = deepcopy(r)
        if key == "grade":
            out["intro"]["items"]["support"]["score"] = bad
        if key == "total":
            out["intro"]["total"] = bad
        if key == "severity":
            out["body"]["items"]["rigor"][0]["level"] = bad
        if key == "body score":
            out["body"]["score"] = bad
        if key == "mode":
            out["mode"] = bad
        with pytest.raises((ValueError, ValidationError)):
            validate(out)


def test_citation_offsets_uniqueness_and_html_escaping():
    e = Evidence()
    blocks = {
        "B0001": "A <script> condition shared here.",
        "B0002": "Another shared fact.",
    }
    q = e.locate(blocks, "B0001", "<script> condition")
    assert blocks[q["block"]][q["start"] : q["end"]] == q["quote"]
    for key, quote in (
        ("B0001", "shared"),
        ("B0008", "condition"),
        ("B0001", "never appears"),
    ):
        with pytest.raises(EvidenceError):
            e.locate(blocks, key, quote)
    with pytest.raises(EvidenceError):
        e.locate({"B0001": "repeat repeat"}, "B0001", "repeat")
    out = json.loads(
        (ROOT / "examples/publication_review/6a0e7009/report.json").read_bytes()
    )
    out["intro"]["claim"] = "<script>alert(1)</script>"
    assert "<script>" not in html_report(out) and "&lt;script&gt;" in html_report(out)
    assert "<script>" not in markdown(out)


@pytest.mark.parametrize(("text", "quote", "context"), [
    ("前句。 \n结论有条件！ 后句？", "有条件", "结论有条件！"),
    ("First. Value 2.25 is exact. Next?", "2.25", "Value 2.25 is exact."),
    ("Before! Start here. Next line? After.", "here. Next", "Start here. Next line?"),
    ("Start at block edge? Last sentence", "edge?", "Start at block edge?"),
    ("Start at block edge? Last sentence", "Last", "Last sentence"),
])
def test_evidence_sentence_context(text, quote, context):
    c = Evidence().locate({"B0001": text}, "B0001", quote)
    assert c["context"] == context
    assert context[c["quote_start_in_context"]:c["quote_end_in_context"]] == quote
    assert text[c["start"]:c["end"]] == quote


def test_context_limits_and_visible_part_of_long_quote():
    for left, quote, right in [
        ("a" * 600, "hit", "b" * 600), ("", "hit", "z" * 600),
        ("a" * 600, "hit", ""), ("a" * 300, "<x>" * 160, "b" * 300),
    ]:
        text = left + quote + right
        c = Evidence().locate({"B0001": text}, "B0001", quote)
        ctx = c["context"]
        assert len(ctx) == 400 and c["quote"] == quote
        assert ctx.startswith("…") == bool(left) and ctx.endswith("…") == bool(right)
        marked = ctx[c["quote_start_in_context"]:c["quote_end_in_context"]]
        if len(quote) < 400:
            assert marked == quote
        else:
            assert len(marked) == 398 and marked in quote
    for format_report in (markdown, html_report):
        r = sample("6a0e7009")
        r["intro"]["items"]["advance"]["citations"] = [c]
        text = format_report(r)
        assert "…<mark>" in text and "</mark>…" in text and "<x>" not in text


def test_current_and_archived_report_versions(tmp_path, capsys):
    with pytest.raises(SystemExit) as result:
        main(["--version"])
    assert result.value.code == 0 and capsys.readouterr().out.strip() == "publication-review 1.1.0"
    new = review({"introduction": ""}, offline=True, cache=tmp_path)
    assert new["schema_version"] == "1.1.0"
    assert date.fromisoformat(new["generated_at"]) == date.today()
    assert new["generated_at"] in html_report(new) and new["generated_at"] in markdown(new)
    for version in ("1.0.0", "1.0.1"):
        old = sample("6a0e7009")
        old["schema_version"] = version
        old_schema = SCHEMA_PATH.with_name(f"report-{version}.schema.json")
        Draft202012Validator(json.loads(old_schema.read_bytes())).validate(old)
        assert validate(old) and "generated_at" not in old
        assert f"Schema v{version}" in html_report(old) and f"Schema v{version}" in markdown(old)


def test_optional_finding_links_and_citation_markup():
    r = sample("6a0e7009")
    r["schema_version"] = "1.1.0"
    finding = r["body"]["items"]["rigor"][0]
    finding.update(title="短标题 <x>", targets=[1])
    c = Evidence().locate({"B0001": "Before. Text <b>\n  and end. After."}, "B0001", "<b>\n  and")
    finding["citations"] = [c]
    for use_offsets in (True, False):
        if not use_offsets:
            del c["quote_start_in_context"], c["quote_end_in_context"]
        for render in (html_report, markdown):
            result = render(r)
            assert "短标题 &lt;x&gt;" in result and "对应承诺 ①" in result
            assert 'Text <mark>&lt;b&gt; and</mark> end.' in result
    for bad_date in ("not a date", "2026-02-31"):
        with pytest.raises(ValidationError):
            validate(dict(r, generated_at=bad_date))


@pytest.mark.parametrize(
    "payload,expect",
    [
        (
            "We use a third-party baseline from https://github.com/pytorch/pytorch.",
            "screened",
        ),
        ("Our code is available at https://github.com/lab/our-method.", "blocked"),
        (
            "We use https://github.com/mylab/releases (our repository) for all runs.",
            "blocked",
        ),
        (
            "Our project page is available at https://example.org/anonymous.4open.science/model.",
            "blocked",
        ),
        (
            "Our code is available at https://anonymous.4open.science/r/anon-123.",
            "screened",
        ),
        (
            "In our code we use PyTorch (https://github.com/pytorch/pytorch).",
            "screened",
        ),
        ("This paper was accepted at a conference.", "blocked"),
        ("Correspondence: submitting.author@example.org", "blocked"),
        ("This work was supported by grant NSF-123456.", "blocked"),
    ],
)
def test_screen_before_url_mask(payload, expect):
    doc = dict(PAPER, introduction=INTRO_TEXT + " " + payload)
    src = prepare(doc, "intro", "strict")
    assert src.intro_check["anonymity"] == expect and "https://" not in str(src.intro)
    assert mask("Library https://example.org/a.") == "Library [URL]."


@pytest.mark.parametrize(
    "url,punctuation",
    [
        ("https://example.org/data", "。"),
        ("www.example.org/数据?fold=1,2#结果", "，"),
        ("example.org/data", "；"),
    ],
)
def test_numbered_intro_keeps_chinese_prose_after_url(url, punctuation):
    prefix = "我们使用第三方数据集 "
    suffix = punctuation + "实验结果表明，新方法优于基线。"
    src = prepare({"introduction": prefix + url + suffix}, "intro")
    assert src.intro == {"I0001": prefix + "[URL]" + suffix}


def test_no_call_on_contaminated_or_incomplete_input(tmp_path):
    with patch("publication_review.reader.batch.run", side_effect=AssertionError):
        a = review(
            dict(PAPER, front="Jane Example\nUniversity of Example"),
            anonymity="strict",
            mode="full",
            transport="batch",
            cache=tmp_path,
        )
    assert not a["quality"]["billing"]["receipts"] and a["intro"]["total"] is None
    for body in (
        [],
        [{"section": "Methods", "text": "missing results"}],
        [{"section": "Conclusion", "text": ""}],
        {"bogus": "shape"},
    ):
        seen = []
        with patch(
            "publication_review.reader.batch.run",
            side_effect=fake_transport(answers(), seen),
        ):
            r = review(
                dict(PAPER, body=body), mode="full", transport="batch", cache=tmp_path
            )
        assert (
            all(k == "v1" for k, _ in seen)
            and r["intro"]["total"] == 8
            and r["body"]["status"] == "withheld"
        )
    with patch("publication_review.reader.batch.run", side_effect=AssertionError):
        missing = review(
            PAPER,
            mode="intro",
            transport="batch",
            cache=tmp_path / "empty",
            offline=True,
        )
    assert (
        missing["intro"]["status"] == "withheld"
        and missing["quality"]["billing"]["new_usd"] == "0"
    )


def test_markdown_boundaries_and_identity_registry():
    raw = (
        "# Anonymous Paper\n## 1 Introduction\n"
        + INTRO_TEXT
        + "\n### Methods\nSensitive body here.\n## Results\nMore.\n## Conclusion\nEnd."
    )
    parsed = read_md(raw, "intro")
    assert "Sensitive" not in parsed["introduction"] and "body" not in parsed
    assert (
        prepare(
            dict(
                PAPER,
                introduction=INTRO_TEXT + " Formerly at Example Research Lab.",
                known_identities=["Example Research Lab"],
            ),
            "intro",
            "strict",
        ).intro_check["anonymity"]
        == "blocked"
    )
    assert (
        prepare(
            dict(PAPER, introduction=INTRO_TEXT + "\n2 Methods\nmore"), "intro"
        ).intro_check["completeness"]
        == "blocked"
    )
    assert (
        prepare(
            dict(PAPER, introduction=INTRO_TEXT + "\nResults show an improvement."),
            "intro",
        ).intro_check["completeness"]
        == "screened"
    )


def test_retry_before_submission_is_charged_only_on_success(tmp_path):
    with patch(
        "publication_review.reader.batch.run",
        side_effect=RuntimeError("missing project key"),
    ):
        first = review(PAPER, transport="batch", cache=tmp_path)
    assert first["quality"]["billing"]["new_usd"] == "0"
    assert first["quality"]["billing"]["receipts"][0]["origin"] == "not_submitted"
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(answers(), []),
    ):
        retry = review(PAPER, transport="batch", cache=tmp_path)
    assert retry["quality"]["billing"]["new_input_tokens"] == 100
    assert retry["quality"]["billing"]["new_usd"] != "0"


def test_archive_reports_schema_and_offline_rank():
    expected = dict(cebdba6c=6.5, **{"6739e450": 8.5, "6a0e7009": 10.5})
    for k in SAMPLES:
        folder = ROOT / "examples/publication_review" / k
        r = validate(json.loads((folder / "report.json").read_bytes()))
        assert sample(k) == r
        assert r["intro"]["total"] == expected[k] and r["body"]["status"] == "ready"
        assert (
            r["quality"]["citations"]["failed"] == 0
            and r["quality"]["billing"]["new_usd"] == "0"
        )
        assert (folder / "report.md").read_text() == markdown(r) and (
            folder / "report.html"
        ).read_text() == html_report(r)
    theory = json.loads(
        (ROOT / "examples/publication_review/6a0e7009/report.json").read_bytes()
    )
    assert theory["body"]["items"]["rigor"][0]["level"] == "minor"
    assert theory["body"]["items"]["promise_match"][0]["level"] == "high"


def test_resumable_transport_uses_one_batch_and_keeps_billed_usage(tmp_path):
    from publication_review import batch
    from publication_review.reader import request_for

    req = request_for("claims", {"introduction": {"I0001": INTRO_TEXT}})
    answer = answers()["claims"]
    provider = {
        "id": "resp_fixture",
        "model": batch.MODEL,
        "status": "completed",
        "usage": {
            "input_tokens": 100,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 20,
        },
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": json.dumps(answer)}],
            }
        ],
    }
    wire = {
        "custom_id": req["custom_id"],
        "response": {"status_code": 200, "body": provider},
    }

    def http(method, path, data=None, *args, **kwargs):
        if (method, path) == ("POST", "files"):
            assert req["custom_id"].encode() in data
            return {"id": "file_fixture"}
        if (method, path) == ("POST", "batches"):
            assert json.loads(data)["endpoint"] == "/v1/responses"
            return {"id": "batch_fixture"}
        if (method, path) == ("GET", "batches/batch_fixture"):
            return {
                "status": "completed",
                "request_counts": {"completed": 1},
                "output_file_id": "file_output",
            }
        assert (method, path) == ("GET", "files/file_output/content")
        return json.dumps(wire).encode()

    with patch.object(batch, "request", side_effect=http) as calls:
        first = batch.run([req], tmp_path)
    with patch.object(batch, "request", side_effect=AssertionError):
        assert batch.run([req], tmp_path) == first
    result = first[req["custom_id"]]
    assert calls.call_count == 4 and result["answer"] == answer
    assert result["usage"]["input_tokens"] == 100 and result["route"] == "Batch"


def test_sync_author_full_and_offline_replay(tmp_path, monkeypatch):
    from threading import Event

    requests = []
    replies = answers()
    intro_started, risks_started = Event(), Event()
    manuscript = dict(
        PAPER,
        front="Avery Example, Example University",
        known_identities=["Avery Example"],
        body=[
            *PAPER["body"],
            {"section": "Acknowledgements", "text": "We thank Avery Example."},
            {"section": "References", "text": "Private bibliography."},
        ],
    )

    def http(method, path, data, **kwargs):
        body = json.loads(data)
        stage = body["text"]["format"]["name"].removeprefix("publication_")
        assert method == "POST" and path == "responses" and body["store"] is False
        assert all(
            word not in body["input"][1]["content"]
            for word in ("Avery", "University", "bibliography", "Acknowledgements")
        )
        requests.append(stage)
        if stage == "v1":
            intro_started.set()
            # Both the claim extraction and the subsequent body request must
            # be able to run while the independent intro response is pending.
            assert risks_started.wait(5)
        elif stage == "claims":
            assert intro_started.wait(5)
        elif stage == "risks":
            assert json.loads(body["input"][1]["content"])["claims"] == replies["claims"]["claims"]
            risks_started.set()
        return {
            "id": "resp_test",
            "model": body["model"],
            "status": "completed",
            "usage": {
                "input_tokens": 100,
                "output_tokens": 10,
                "input_tokens_details": {"cached_tokens": 5},
            },
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": json.dumps(replies[stage])}
                    ],
                }
            ],
        }

    monkeypatch.setattr("publication_review.batch.request", http)
    r = review(manuscript, mode="full", cache=tmp_path)
    assert sorted(requests) == ["claims", "risks", "v1"]
    assert requests.index("claims") < requests.index("risks")
    assert r["intro"]["total"] == 8 and r["body"]["status"] == "ready"
    billing = r["quality"]["billing"]
    assert [row["stage"] for row in billing["receipts"]] == ["v1", "claims", "risks"]
    assert billing["new_usd"] == "0.0008715"
    assert {row["origin"] for row in billing["receipts"]} == {"sync"}
    cached = review(manuscript, mode="full", cache=tmp_path, offline=True)
    assert cached["intro"] == r["intro"] and cached["body"] == r["body"]
    assert cached["quality"]["citations"] == r["quality"]["citations"]
    assert cached["quality"]["billing"]["new_usd"] == "0"
    assert {row["transport"] for row in cached["quality"]["billing"]["receipts"]} == {
        "sync"
    }
    blocked = review(manuscript, mode="full", cache=tmp_path, anonymity="strict")
    assert blocked["quality"]["introduction"]["anonymity"] == "blocked"
    assert not blocked["quality"]["billing"]["receipts"]
    assert len(requests) == 3


def test_parallel_failures_keep_both_issues_and_skip_unverified_claims(tmp_path):
    replies, calls = answers(), []
    replies["v1"]["judgments"]["advance"]["excerpt_ids"] = [999]
    replies["claims"]["claims"][0]["quote"] = "absent from the manuscript"

    def sync(req):
        record = fake_transport(replies, calls)([req], None)[req["custom_id"]]
        return dict(record, route="Sync")

    with patch("publication_review.reader.sync_request", side_effect=sync):
        report = review(PAPER, mode="full", cache=tmp_path)
    assert sorted(stage for stage, _ in calls) == ["claims", "v1"]
    assert report["intro"]["status"] == report["body"]["status"] == "withheld"
    first, second = report["quality"]["citations"]["issues"]
    assert "I0999" in first and "absent from the manuscript" in second
    assert [r["stage"] for r in report["quality"]["billing"]["receipts"]] == ["v1", "claims"]


def test_frozen_reader_requests_and_assets():
    from hashlib import sha256

    from publication_review.reader import request_for
    from publication_review.rubric import STANDARD

    expected = {
        "v1": "7543c1bdda42491d5a9d550c93d4022ce188f5f321b8c3b04e2c8a59e416b1a6",
        "claims": "bab7586f7bee8dcf229f81d54b764f7bf83c5917bfedefe251d3b6c60cdcb806",
        "risks": "4f332f5cc44a65098b017ff8366a85b5c52fd97dd3c9270375a76031fb16c836",
    }
    assert {
        k: request_for(k, {"test": "frozen-contract"})["custom_id"] for k in expected
    } == expected
    assert request_for("risk_citations", {"references": [
        {"id": "R1", "choices": ["a", "b"]}
    ]})["custom_id"] == "bfb826a74bd88310175be23f89fc3a11af587979be0f503c95cfdcf66345044f"
    manifest = json.loads((STANDARD / "manifest.json").read_bytes())
    for name, expected_hash in manifest["sha256"].items():
        assert sha256((STANDARD / name).read_bytes()).hexdigest() == expected_hash


def test_environment_and_cwd_dotenv(tmp_path, monkeypatch):
    from publication_review.storage import api_key, cache_dir

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    (tmp_path / ".env").write_text(
        'export OPENAI_API_KEY="example-only" # local test\n'
    )
    assert api_key() == "example-only"
    monkeypatch.setenv("OPENAI_API_KEY", "environment-test")
    assert api_key() == "environment-test"
    monkeypatch.setenv("PUBLICATION_REVIEW_CACHE", str(tmp_path / "configured"))
    assert cache_dir() == tmp_path / "configured"
    assert cache_dir(tmp_path) == tmp_path
