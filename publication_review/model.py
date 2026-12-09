"""Versioned author-report contract and source evidence checks."""

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema/publication-review-v1.schema.json"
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
TOKEN_KEYS = (
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_write_tokens",
)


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
    Draft202012Validator(json.loads(SCHEMA_PATH.read_text())).validate(report)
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


class Evidence:
    def __init__(self):
        self.text_count = 0
        self.figure_count = 0
        self.errors = []

    def fail(self, message):
        self.errors.append(message)
        raise EvidenceError(message)

    def locate(self, blocks, block_id, quote):
        if block_id not in blocks or not isinstance(quote, str) or not quote.strip():
            self.fail(f"{block_id} 缺少可核的原文或编号")
        text = blocks[block_id]
        start = text.find(quote)
        if (
            start < 0
            or text.find(quote, start + 1) >= 0
            or any(quote in other for key, other in blocks.items() if key != block_id)
        ):
            self.fail(f"{block_id} 的短引未能逐字唯一定位")
        self.text_count += 1
        return dict(
            block=block_id,
            kind="text",
            quote=quote,
            source_sha256=sha(text),
            start=start,
            end=start + len(quote),
        )

    def figure(self, block_id, label, image_sha):
        # The archive adapter has verified the original image bytes, unique block and label ruling.
        self.figure_count += 1
        return dict(
            block=block_id,
            kind="figure",
            quote=label,
            source_sha256=image_sha,
            start=None,
            end=None,
        )

    def result(self):
        return dict(
            text_verified=self.text_count,
            figure_verified=self.figure_count,
            failed=len(self.errors),
            issues=self.errors,
        )
