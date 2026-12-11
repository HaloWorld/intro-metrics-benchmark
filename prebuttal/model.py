"""Versioned author-report contract and source evidence checks."""

import hashlib
import json
import math
import re

from jsonschema import Draft202012Validator

from .aggregation import MIN_VALID_INTRO_RUNS, summarize
from .rubric import STANDARD

SCHEMA_PATH = STANDARD / "report.schema.json"
SCHEMA_VERSION = "1.2.0"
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
    if a["status"] == "ready":
        summed = sum(item["score"] for item in a["items"].values())
        if not math.isclose(a["total"], summed, rel_tol=0, abs_tol=0.001):
            raise ValueError("引言总分与四项之和不符")
    if report["schema_version"] == SCHEMA_VERSION:
        check_aggregation(a)
    if (report["mode"] == "intro") != (report["body"]["status"] == "not_requested"):
        raise ValueError("正文状态与模式不符")
    return report


def check_aggregation(intro):
    agg = intro["aggregation"]
    mask = [v is not None for v in agg["run_totals"]]
    if sum(mask) != agg["valid_runs"] or (sum(mask) >= MIN_VALID_INTRO_RUNS) != (intro["status"] == "ready"):
        raise ValueError("引言有效轮数与出分状态不符")
    if intro["status"] == "withheld":
        return
    items = intro["items"]
    by_run = list(zip(*(items[d]["run_scores"] for d in INTRO)))
    if any(any((v is not None) != valid for v in row) for row, valid in zip(by_run, mask)):
        raise ValueError("引言各维的有效轮次不一致")
    summary, total, stats = summarize([r if ok else None for r, ok in zip(by_run, mask)], INTRO)
    if any(agg[k] != value for k, value in summary.items()) or total != intro["total"]:
        raise ValueError("引言聚合结果与各轮分数不符")
    if any(items[d][k] != value for d in INTRO for k, value in stats[d].items()):
        raise ValueError("引言分项与各轮分数不符")


class EvidenceError(ValueError):
    """An answer did not identify unique evidence in the actual manuscript."""


SENTENCE_END = re.compile(r"[。！？.!?](?=\s|$)")
CONTEXT_LIMIT = 400
REDACTION = re.compile(r"\[redacted\]|\[URL\]")


def sentence_span(text, start, end):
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
    return left, right


def citation_context(text, start, end):
    """Find the surrounding sentence(s) without changing the verified source span."""
    left, right = sentence_span(text, start, end)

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


def quote_preview(text, limit=120):
    line = "".join(c for c in " ".join(str(text).split()) if c.isprintable())
    return line if len(line) <= limit else line[:limit - 1] + "…"


def block_list(blocks):
    shown = "、".join(blocks[:5])
    return shown if len(blocks) <= 5 else f"{shown} 等 {len(blocks)} 段"


def distinct_span(text, start, end, alternatives):
    """Extend an already identified occurrence using verbatim, unmasked source only."""
    left = max(0, start - CONTEXT_LIMIT)
    right = min(len(text), end + CONTEXT_LIMIT)
    for marker in REDACTION.finditer(text):
        if marker.end() <= start:
            left = max(left, marker.end())
        elif marker.start() >= end:
            right = min(right, marker.start())
            break
        else:
            return None

    sentence = sentence_span(text, start, end)
    spans = [sentence]
    # An identical sentence may need its preceding or following words to distinguish it.
    for margin in (24, 80, CONTEXT_LIMIT):
        a, b = max(left, start - margin), min(right, end + margin)
        spans.extend(((a, end), (start, b), (a, b)))
    for a, b in spans:
        if left <= a and b <= right:
            while a < start and text[a].isspace():
                a += 1
            while b > end and text[b - 1].isspace():
                b -= 1
            candidate = text[a:b]
            if all(candidate not in other for other in alternatives):
                return a, b
    return None


class Evidence:
    def __init__(self):
        self.text_count = 0
        self.errors = []
        self.context_notes = []

    def extend(self, other):
        self.text_count += other.text_count
        self.errors.extend(other.errors)
        self.context_notes.extend(other.context_notes)

    def fail(self, message):
        self.errors.append(message)
        raise EvidenceError(message)

    def raise_issues(self, since, scope):
        issues = self.errors[since:]
        if issues:
            raise EvidenceError(f"{scope}有 {len(issues)} 处引文未通过核验。\n" + "\n".join(issues))

    def locate(self, blocks, block_id, quote, *, expand=False, allow_redacted_block=False):
        if not isinstance(quote, str) or not quote.strip():
            self.fail(f"{quote_preview(block_id)} 的引文为空，缺少可核对的原文。")
        whole_intro = (
            allow_redacted_block and not expand and re.fullmatch(r"I[0-9]{4,}", block_id)
            and blocks.get(block_id) == quote
            and any(c.isalnum() for c in REDACTION.sub("", quote))
        )
        if REDACTION.search(quote) and not whole_intro:
            self.fail(f"{quote_preview(block_id)} 的引文含脱敏替换符，无法核对原稿。")
        label = f"{quote_preview(block_id)} 引文“{quote_preview(quote)}”"
        if block_id not in blocks:
            self.fail(f"{label} 指向的编号不存在。")
        text = blocks[block_id]
        start = text.find(quote)
        others = [k for k, v in blocks.items() if k != block_id and quote in v]
        if start < 0:
            where = f"原文见于 {block_list(others)}。" if others else "其余编号段落也没有匹配。"
            self.fail(f"{label} 在指定段落找不到逐字匹配。{where}")
        elsewhere = f"相同原文还见于 {block_list(others)}。" if others else ""
        second = text.find(quote, start + 1)
        if second >= 0:
            self.fail(f"{label} 在本段至少出现两次，字符起点为 {start}、{second}。" + elsewhere)
        end = start + len(quote)
        if not whole_intro and any(m.start() < end and start < m.end() for m in REDACTION.finditer(
            text, max(0, start - len("[redacted]")), end + len("[redacted]")
        )):
            self.fail(f"{quote_preview(block_id)} 的引文覆盖了脱敏替换符，无法核对原稿。")
        if others:
            span = None
            if expand:
                span = distinct_span(text, start, end, [blocks[k] for k in others])
            if span is None:
                why = (
                    f"在本段前后各 {CONTEXT_LIMIT} 个字符内，找不到避开脱敏标记的唯一引文。"
                    if expand else ""
                )
                self.fail(f"{label} 在本段出现一次。{elsewhere}{why}")
            start, end = span
            self.context_notes.append(
                f"{label} 在本段只出现一次，也见于 {block_list(others)}，已用本段连续原文补全并核验。"
            )
            quote = text[start:end]
        self.text_count += 1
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
