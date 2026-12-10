"""Versioned author-report contract and source evidence checks."""

import hashlib
import json
import re

from jsonschema import Draft202012Validator

from .rubric import STANDARD

SCHEMA_PATH = STANDARD / "report.schema.json"
SCHEMA_VERSION = "1.1.0"
_SCHEMA = Draft202012Validator(
    json.loads(SCHEMA_PATH.read_bytes()),
    format_checker=Draft202012Validator.FORMAT_CHECKER,
)
INTRO = {
    "advance": "相对最接近前作的推进",
    "mechanism": "机制为何解决限制",
    "support": "核心主张与证据的匹配",
    "leverage": "问题分量与推进杠杆",
}
AXES = {
    "robustness": "跨设置与消融",
    "rigor": "推导与设计严谨性",
    "comparators_cost": "基线公平性与隐性代价",
    "promise_match": "证据与承诺匹配度",
}
LEVELS = {
    "high": "高风险（可能动摇核心主张，须重点核实）",
    "minor": "次要提醒（行文澄清或笔误修补即可）",
    "clear": "未发现明显缺口",
    "external": "主文未展开该补充细节",
}
TYPES = ("method", "theory", "resource", "empirical", "unknown")
TIP = "②项可用评测设计怎样区分备选解释、定理依靠什么条件或观测怎样排除混杂来说明。请勿为了提高这一项而虚构新机制。"


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def validate(report):
    _SCHEMA.validate(report)
    a = report["intro"]
    if a["status"] == "ready" and a["total"] != sum(
        item["score"] for item in a["items"].values()
    ):
        raise ValueError("引言总分与四项之和不符")
    if (report["mode"] == "intro") != (report["body"]["status"] == "not_requested"):
        raise ValueError("正文状态与模式不符")
    return report


class EvidenceError(ValueError):
    """An answer did not identify unique evidence in the actual manuscript."""


SENTENCE_END = re.compile(r"[。！？.!?](?=\s|$)")
CONTEXT_LIMIT = 400


def citation_context(text, start, end):
    """Find the surrounding sentence(s) without changing the verified source span."""
    left, right = 0, len(text)
    for match in SENTENCE_END.finditer(text):
        if match.end() <= start:
            left = match.end()
        if match.end() >= end:
            right = match.end()
            break
    while left < start and text[left].isspace():
        left += 1
    while right > end and text[right - 1].isspace():
        right -= 1

    prefix = suffix = ""
    if right - left > CONTEXT_LIMIT:
        # Center on the hit, shifting to use spare room at either sentence edge.
        window = max(left, min((start + end - CONTEXT_LIMIT) // 2, right - CONTEXT_LIMIT))
        stop = window + CONTEXT_LIMIT
        prefix = "…" if window > left else ""
        suffix = "…" if stop < right else ""
        left, right = window + len(prefix), stop - len(suffix)
    return {
        "context": prefix + text[left:right] + suffix,
        "quote_start_in_context": len(prefix) + max(start, left) - left,
        "quote_end_in_context": len(prefix) + min(end, right) - left,
    }


class Evidence:
    def __init__(self):
        self.text_count = 0
        self.errors = []

    def fail(self, message):
        self.errors.append(message)
        raise EvidenceError(message)

    def locate(self, blocks, block_id, quote):
        if block_id not in blocks or not isinstance(quote, str) or not quote.strip():
            self.fail(f"{block_id} 缺少可核的原文或编号")
        if "[redacted]" in quote or "[URL]" in quote:
            self.fail(f"{block_id} 的短引含脱敏替换，无法逐字核对原稿")
        text = blocks[block_id]
        start = text.find(quote)
        if (
            start < 0
            or text.find(quote, start + 1) >= 0
            or any(quote in other for key, other in blocks.items() if key != block_id)
        ):
            self.fail(f"{block_id} 的短引未能逐字唯一定位")
        self.text_count += 1
        end = start + len(quote)
        return {
            "block": block_id,
            "kind": "text",
            "quote": quote,
            "source_sha256": sha(text),
            "start": start,
            "end": end,
            **citation_context(text, start, end),
        }

    def result(self):
        return {
            "text_verified": self.text_count,
            "figure_verified": 0,
            "failed": len(self.errors),
            "issues": self.errors,
        }
