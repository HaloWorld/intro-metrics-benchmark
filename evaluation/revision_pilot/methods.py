from types import SimpleNamespace

from jsonschema import Draft202012Validator

from publication_review import rubric
from publication_review.model import Evidence, canonical, sha
from publication_review.reader import POLICY, request_for
from publication_review.review import intro_result

from .common import DIMS, HERE, read

PAIR_SCHEMA = read(HERE / "pairwise.schema.json")
PAIR_PROMPT = (
    POLICY
    + """
独立比较匿名引言 X 与 Y。下附冻结 V1 量表，以其中四项的科学含义和相同主张范围判读双方。
仅语言润色、同义改写、调换句序、增加篇幅或“首次/SOTA”口号，且未新增实质证据、未补清必要条件、
未收紧或核实主张范围，必须判 indistinguishable。对等价表述不奖励更流畅或更长的一侧。
先检查两版是否在谈同一核心主张，再逐维比较。③要通读整篇搜寻改变主张范围的量词、假设、
适用边界与反证，分别核对相应结果。若两版各有得失而无法确定净方向，可以判无法区分。
key_differences 每条给维度、双方原句编号、支持方向、变化类别，并用一句中文指出实际补清或删去的条件或证据。
若一版纯新增条件、推导或例子，另一版没有对应段落，缺失侧须引用最相关的核心主张句或相邻上下文编号，并说明该处缺了什么，不能留空。
判胜至少给一条双侧可定位且支持胜方的实质差异。remaining_gaps 标明优版或两版仍缺证据的具体主张或
范围限定，绑定各自实际涉及的编号；只涉及一侧时另一侧填空列表。确无可据的发现填空列表。
编号使用 I0001 形式。无法区分时幅度填 none。认出或材料不可用时勾选对应字段并说明原因，
其余判定字段以 indistinguishable、none、空列表占位。不预测录用，不给绝对分。

量表原文
"""
)


def assessment_request(arm, views, slot):
    if arm == "A":
        return request_for("v1", {"introduction": views[slot]["blocks"]})
    x, y = slot
    req = request_for("v1", {})
    body = req["body"]
    body["input"][0]["content"] = PAIR_PROMPT + rubric.RUBRIC.read_text()
    body["input"][1]["content"] = canonical(
        {"X": views[x]["blocks"], "Y": views[y]["blocks"]}
    )
    body["text"]["format"].update(name="revision_comparison", schema=PAIR_SCHEMA)
    body["max_output_tokens"] = 5500
    req["custom_id"] = sha(canonical(body))
    return req


def check_single(view, answer):
    blocks = view["blocks"]
    source = SimpleNamespace(
        intro=blocks, intro_text=view["text"], joined_tails={}, paper_type="unknown"
    )
    intro = intro_result(source, blocks, answer, Evidence())
    for dim, item in intro["items"].items():
        for field in ("reason_zh", "half_step_zh"):
            item[field] = answer["judgments"][dim][field]
    return {
        "total": intro["total"],
        "main_claim_zh": intro["claim"],
        "items": intro["items"],
    }


def checked_refs(view, ids):
    if len(set(ids)) != len(ids):
        raise ValueError("同一条发现含重复引用编号")
    refs = []
    for ident in ids:
        blocks = view["blocks"]
        if ident not in blocks:
            raise ValueError(f"{ident} 在该版本不存在")
        quote = blocks[ident]
        pos = view["text"].find(quote)
        if pos < 0 or view["text"].find(quote, pos + 1) >= 0:
            raise ValueError(f"{ident} 的原句在整篇引言中不能唯一定位")
        refs.append(Evidence().locate(blocks, ident, quote))
    return refs


def check_pair(views, slot, answer):
    Draft202012Validator(PAIR_SCHEMA).validate(answer)
    verdict = answer["verdict"]
    winning = verdict != "indistinguishable"
    if winning != (answer["magnitude"] != "none"):
        raise ValueError("胜负和幅度不一致")
    if winning and answer["change_classification"] not in (
        "mixed",
        "substantive_evidence_or_scope",
    ):
        raise ValueError("仅措辞或无变化不支持判胜")
    result = {
        k: answer[k]
        for k in ("verdict", "magnitude", "change_classification", "dimensions")
    }
    supported = False
    for field in ("key_differences", "remaining_gaps"):
        result[field] = []
        for item in answer[field]:
            refs = {
                side: checked_refs(views[slot[i]], item[side.lower() + "_excerpt_ids"])
                for i, side in enumerate(("X", "Y"))
            }
            if not item["explanation_zh"].strip() or not any(refs.values()):
                raise ValueError("发现须有非空说明及可回查原句")
            if (
                field == "key_differences"
                and all(refs.values())
                and item["basis"] == "substantive_evidence_or_scope"
                and item["favors"] == verdict
            ):
                supported = True
            result[field].append({**item, "citations": refs})
    if winning and not supported:
        raise ValueError("判胜缺少指向胜方的双侧实质证据")
    return result


def technical(reason, detail):
    return {"status": "NA", "reason": reason, "detail": detail}


def combine(arm, runs):
    slots = ("A", "B") if arm == "A" else ("AB", "BA")
    result = {"slots": runs, "order_contradiction": False, "one_sided_tie": False}
    failed = [s for s in slots if s in runs and runs[s]["status"] == "NA"]
    if failed:
        return {
            **result,
            "status": "NA",
            "reasons": {s: runs[s]["reason"] for s in failed},
        }
    if any(s not in runs for s in slots):
        return {**result, "status": "pending"}
    ids = [runs[s]["response_id"] for s in slots]
    if not all(ids) or len(set(ids)) < 2:
        return {
            **result,
            "status": "NA",
            "reasons": {"pair": "api_error"},
            "detail": "两次调用缺少独立的 response_id",
        }
    result["status"] = "ready"
    if arm == "A":
        a, b = (runs[s]["value"] for s in slots)
        ds = {d: b["items"][d]["score"] - a["items"][d]["score"] for d in DIMS}
        delta = b["total"] - a["total"]
        result.update(
            delta=delta,
            dim_delta=ds,
            l1=sum(map(abs, ds.values())),
            main_claim_zh={"A": a["main_claim_zh"], "B": b["main_claim_zh"]},
            verdict="B" if delta > 0 else "A" if delta < 0 else "indistinguishable",
        )
    else:
        winners = [
            {
                "X_better": s[0],
                "Y_better": s[1],
                "indistinguishable": "indistinguishable",
            }[runs[s]["value"]["verdict"]]
            for s in slots
        ]
        result["verdict"] = (
            winners[0] if winners[0] == winners[1] else "indistinguishable"
        )
        if winners[0] != winners[1]:
            result["one_sided_tie"] = "indistinguishable" in winners
            result["order_contradiction"] = not result["one_sided_tie"]
    return result
