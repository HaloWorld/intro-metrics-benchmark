import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator

from publication_review import batch
from publication_review.model import REDACTION, Evidence, EvidenceError, canonical
from publication_review.reader import POLICY, TEXT, array, obj, receipt

HERE = Path(__file__).resolve().parent
DEFINITIONS = json.loads((HERE / "checklist.json").read_bytes())
ITEMS = tuple(row["id"] for row in DEFINITIONS)
DIMENSIONS = ("advance", "mechanism", "support", "leverage")
TYPES = ("method", "theory", "empirical", "resource")
DIM_ITEMS = dict(zip(DIMENSIONS, (ITEMS[i : i + 4] for i in range(0, 16, 4))))
FLOOR_ITEMS = tuple(key for key in ITEMS if key[2] == "B")
ID = {"type": "string", "pattern": "^I[0-9]{4}$"}


SCHEMA = obj(
    recognized={"type": "boolean"},
    unusable={"type": "boolean"},
    exclusion_reason_zh=TEXT,
    paper_type={"type": "string", "enum": list(TYPES)},
    main_claim_zh=TEXT,
    scope_qualifiers=array(obj(excerpt_ids=array(ID, 1, 2), qualifier_zh=TEXT), 0, 8),
    items=obj(**{k: {"$ref": "#/$defs/judgment"} for k in ITEMS}),
)
SCHEMA["$defs"] = {
    "judgment": obj(
        met={"type": "boolean"}, excerpt_ids=array(ID, 0, 3), reason_zh=TEXT
    )
}
# The Responses strict subset does not require conditional keywords on the wire.
# The full local contract also rejects a positive judgment with no evidence.
LOCAL_SCHEMA = deepcopy(SCHEMA)
LOCAL_SCHEMA["$defs"]["judgment"]["allOf"] = [
    {
        "if": {"properties": {"met": {"const": True}}},
        "then": {"properties": {"excerpt_ids": {"minItems": 1}}},
    }
]
VALIDATOR = Draft202012Validator(LOCAL_SCHEMA)
PROMPT = (
    POLICY
    + """
你核查匿名论文引言中已经写明的事实。理论、方法、实证、资源稿都可以满足所有项。不得输出数字评分、票数、分数段或总评。“首次”“SOTA”、篇幅和语言流畅程度本身不构成证据。
先通读整篇引言，判主要贡献类型，用一句中文概括唯一核心主张。先列 scope_qualifiers，再做清单。逐段寻找会改变检验要求的宽泛措辞、全称或数量词、适用对象、前提、例外、范围收窄或扩张。用 0–8 条覆盖全部实质限定，同义限定可合并。每条写一句中文，并引 1–2 个原句编号。S_B2 须逐条与实际结果及其对象核对。若存在仍未收窄的明显越界主张，S_B2 为 false。证据限于引言实际报告的结果，不猜正文。M_S1 和 S_S2 的停止线按下列原文执行。
逐项独立判定。true 需要 1–3 个共同直接支持整项的编号。false 可引 0–3 个最相关编号，完全未提时用空列表，并用一句中文指明缺少的客观事实。每条引用用实际 Ixxxx 字符串，同一列表内不重复。只给编号，不抄原文。理由仅描述文中证据是否满足该项。认出具体论文或材料不可读时如实设置对应标志，说明原因，其余项可填 false、空编号及简短排除理由。
"""
    + "\n".join(f"{r['id']} {r['name']}。{r['criterion_zh']}" for r in DEFINITIONS)
)


def request(blocks, custom_id):
    return {
        "custom_id": custom_id,
        "method": "POST",
        "url": "/v1/responses",
        "body": {
            "model": batch.MODEL,
            "store": False,
            "reasoning": {"effort": "medium"},
            "input": [
                {"role": "developer", "content": PROMPT},
                {"role": "user", "content": canonical({"introduction": blocks})},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "intro_checklist_v2a",
                    "strict": True,
                    "schema": SCHEMA,
                }
            },
            "max_output_tokens": 5000,
        },
    }


def score(flags):
    floor = sum(flags[k] for k in FLOOR_ITEMS)
    total = sum(flags.values())
    return {
        "items": flags,
        "floor_score": floor,
        "strength_score": total - floor,
        "total": total,
        "dims": [sum(flags[k] for k in keys) for keys in DIM_ITEMS.values()],
        "floor_pass": {
            "all_8": floor == 8,
            "at_least_7_and_support": floor >= 7 and flags["S_B1"] and flags["S_B2"],
        },
    }


def validate(paper, slot, record):
    base = {k: slot[k] for k in ("custom_id", "paper_id", "corpus", "round")}
    base.update(
        response_id=record.get("response_id"),
        billing=receipt("v2_checklist", record, "batch"),
    )

    def fail(status, detail, redaction=False):
        return dict(base, status=status, detail=detail, redaction=redaction)

    if (
        slot["custom_id"] != record["fingerprint"]
        or record.get("model") != batch.MODEL
        or not isinstance(record.get("response_id"), str)
        or not record["response_id"].strip()
        or not record.get("usage")
    ):
        return fail("api_error", record["status"])
    if record["status"] != "completed":
        return fail(
            "citation_or_schema_fail"
            if record["status"] == "invalid_answer"
            else "api_error",
            record["status"],
        )
    answer = record["answer"]
    if not VALIDATOR.is_valid(answer):
        return fail("citation_or_schema_fail", "strict_schema")
    excluded = answer["recognized"] or answer["unusable"]
    problems, cited = [], set()
    if excluded and not answer["exclusion_reason_zh"].strip():
        problems.append("empty_exclusion_reason")
    if not excluded and not answer["main_claim_zh"].strip():
        problems.append("empty_main_claim")
    for name, row, reason in [(k, answer["items"][k], "reason_zh") for k in ITEMS] + [
        (f"scope_{i + 1}", q, "qualifier_zh")
        for i, q in enumerate(answer["scope_qualifiers"])
    ]:
        refs = row["excerpt_ids"]
        if len(refs) != len(set(refs)):
            problems.append(name + "/duplicate_id")
        if not row[reason].strip():
            problems.append(name + "/empty_reason")
        cited.update(refs)
    evidence, blocks, redacted = Evidence(), paper["blocks"], False
    for ident in sorted(cited):
        if ident not in blocks:
            problems.append(ident + "/unknown_id")
            continue
        try:
            evidence.locate(blocks, ident, blocks[ident])
        except EvidenceError:
            bad_mask = bool(REDACTION.search(blocks[ident]))
            redacted |= bad_mask
            problems.append(ident + ("/REDACTION" if bad_mask else "/nonunique_quote"))
    if problems:
        return fail("citation_or_schema_fail", ", ".join(problems), redacted)
    if excluded:
        return fail(
            "recognized" if answer["recognized"] else "unusable",
            answer["exclusion_reason_zh"],
        )
    return dict(
        base,
        status="valid",
        paper_type=answer["paper_type"],
        main_claim_zh=answer["main_claim_zh"],
        scope_qualifiers=answer["scope_qualifiers"],
        **score({k: answer["items"][k]["met"] for k in ITEMS}),
    )


def exclude_reused(records):
    counts = Counter(r["response_id"] for r in records.values() if r.get("response_id"))
    for r in records.values():
        if counts.get(r.get("response_id"), 0) > 1:
            for k in (
                "items",
                "total",
                "dims",
                "floor_score",
                "strength_score",
                "floor_pass",
            ):
                r.pop(k, None)
            r.update(
                status="api_error", detail="duplicate_response_id", redaction=False
            )
