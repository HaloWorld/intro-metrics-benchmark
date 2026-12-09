"""Offline product contract, original sample reports and isolated Batch entry point."""

import json
import os
from copy import deepcopy
from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator, ValidationError

from publication_review import SCHEMA_PATH, review, validate
from publication_review.archive import SAMPLES, sample
from publication_review.model import AXES, INTRO, LEVELS, ROOT, Evidence, EvidenceError
from publication_review.render import html_report, markdown
from publication_review.source import markdown as read_md, mask, prepare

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
    v1 = dict(
        main_claim_zh="听众能独立校验评测结果。",
        listed_order_tiebreak=False,
        recognized=False,
        unusable=False,
        exclusion_reason_zh="",
        reservations_zh={k: "还需限定测量范围。" for k in INTRO},
        judgments={k: deepcopy(one) for k in INTRO},
        support_roles={"scope": [1], "results": [1]},
        paper_type="resource",
        revisions={k: "写明录音条件和对照指标。" for k in INTRO},
    )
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
            key: dict(
                fingerprint=key,
                model=wire["model"],
                route="Batch",
                response_id="resp_fixture",
                status="completed",
                usage=dict(
                    input_tokens=100,
                    output_tokens=10,
                    cached_input_tokens=5,
                    cache_write_tokens=0,
                ),
                answer=replies[stage],
            )
        }

    return run


def test_public_entry_and_local_receipt_replay(tmp_path):
    requests = []
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(answers(), requests),
    ):
        a = review(PAPER, mode="intro", cache=tmp_path)
        b = review(PAPER, mode="full", cache=tmp_path)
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
        c = review(PAPER, mode="full", cache=tmp_path, offline=True)
    assert c["body"] == b["body"] and c["intro"] == b["intro"]
    assert (
        c["quality"]["billing"]["new_usd"] == "0"
        and c["quality"]["billing"]["new_output_tokens"] == 0
    )
    assert all(x in markdown(c) and x in html_report(c) for x in LEVELS.values())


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
        got = review(PAPER, mode="full", cache=tmp_path / "bad-body")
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
        got = review(PAPER, mode="full", cache=tmp_path / "recognition")
    assert got["intro"]["total"] is None and got["body"]["status"] == "ready"


def test_schema_rejects_body_scores_and_illegal_grades(tmp_path):
    Draft202012Validator.check_schema(json.loads(SCHEMA_PATH.read_text()))
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(answers(), []),
    ):
        r = review(PAPER, mode="full", cache=tmp_path)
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
    src = prepare(doc, "intro")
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
            mode="full",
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
            r = review(dict(PAPER, body=body), mode="full", cache=tmp_path)
        assert (
            all(k == "v1" for k, _ in seen)
            and r["intro"]["total"] == 8
            and r["body"]["status"] == "withheld"
        )
    with patch("publication_review.reader.batch.run", side_effect=AssertionError):
        missing = review(PAPER, mode="intro", cache=tmp_path / "empty", offline=True)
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
        first = review(PAPER, cache=tmp_path)
    assert first["quality"]["billing"]["new_usd"] == "0"
    assert first["quality"]["billing"]["receipts"][0]["origin"] == "not_submitted"
    with patch(
        "publication_review.reader.batch.run",
        side_effect=fake_transport(answers(), []),
    ):
        retry = review(PAPER, cache=tmp_path)
    assert retry["quality"]["billing"]["new_input_tokens"] == 100
    assert retry["quality"]["billing"]["new_usd"] != "0"


def test_archive_reports_schema_and_offline_rank():
    expected = dict(cebdba6c=6.5, **{"6739e450": 8.5, "6a0e7009": 10.5})
    for k in SAMPLES:
        folder = ROOT / "examples/publication_review" / k
        r = validate(json.loads((folder / "report.json").read_bytes()))
        assert sample(k) == r
        short = sample(k, mode="intro")
        assert (
            short["intro"] == r["intro"] and short["body"]["status"] == "not_requested"
        )
        assert [e["stage"] for e in short["quality"]["billing"]["receipts"]] == ["v1"]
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


def test_real_source_replay_when_cache_is_available():
    cache = os.environ.get("PUBLICATION_SOURCE_CACHE")
    archive = os.environ.get("PUBLICATION_ARCHIVE_ROOT")
    if not cache or not archive:
        pytest.skip("原件重放另需本地原稿与答卷两个目录")
    with patch("publication_review.reader.batch.run", side_effect=AssertionError):
        for k in SAMPLES:
            full = sample(k, source_cache=cache, archive_root=archive)
            short = sample(k, mode="intro", source_cache=cache, archive_root=archive)
            saved = json.loads(
                (ROOT / "examples/publication_review" / k / "report.json").read_bytes()
            )
            assert short["intro"] == full["intro"] and full == saved
            assert short == sample(k, mode="intro")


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
