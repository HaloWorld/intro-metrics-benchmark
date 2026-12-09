"""Public, single-manuscript API. Only the numbered introduction can produce a rank."""

import os

from .rubric import pilot3
from .model import (
    AXES,
    INTRO,
    ROOT,
    TIP,
    TYPES,
    LEVELS,
    Evidence,
    EvidenceError,
    validate,
)
from .reader import BatchReader, Unavailable, billing
from .source import blocked, prepare


def no_intro(why, typ):
    return dict(
        status="withheld",
        reason=why,
        claim="",
        total=None,
        paper_type=typ,
        mechanism_tip="",
        items=None,
    )


def no_body(status, why):
    return dict(status=status, reason=why, targets=[], items=None)


def intro_result(source, answer, evidence):
    if answer["recognized"] or answer["unusable"]:
        raise Unavailable("读者认出稿件或无法可靠评定引言")
    typ = source.paper_type if source.paper_type != "unknown" else answer["paper_type"]
    if typ not in TYPES:
        raise ValueError("无效稿件类型")
    items = {}
    original = {
        k: answer[k]
        for k in (
            "main_claim_zh",
            "listed_order_tiebreak",
            "recognized",
            "unusable",
            "exclusion_reason_zh",
            "reservations_zh",
            "support_roles",
        )
    }
    original["judgments"] = {}
    for dim in INTRO:
        raw = answer["judgments"][dim]
        if not answer["revisions"][dim].strip():
            raise Unavailable("引言改写建议缺失")
        ids = raw["excerpt_ids"]
        if not ids or len(ids) != len(set(ids)):
            evidence.fail("引言选句编号重复或缺失")
        cites = []
        for n in ids:
            key = f"I{n:04d}"
            cites.append(evidence.locate(source.intro, key, source.intro.get(key, "")))
        original["judgments"][dim] = {
            "quotes": [v["quote"] for v in cites],
            "reason_zh": raw["reason_zh"],
            "half_step_zh": raw["half_step_zh"],
            "level": raw["level"],
        }
        items[dim] = dict(
            score=raw["level"],
            reservation=answer["reservations_zh"][dim],
            revision=answer["revisions"][dim],
            citations=cites,
        )
    # Use the original half-step, main-claim, scope/result and unique-quote acceptance rules.
    if not pilot3.assess({"body": "\n\n".join(source.intro.values())}, original)[
        "valid"
    ]:
        raise Unavailable("编号 V1 原量表的半分、范围或选句检查未通过")
    return dict(
        status="ready",
        reason="",
        claim=answer["main_claim_zh"],
        paper_type=typ,
        total=sum(v["score"] for v in items.values()),
        mechanism_tip=TIP if typ != "method" else "",
        items=items,
    )


def targets_result(source, answer, evidence):
    if answer["status"] != "ready" or not 1 <= len(answer["claims"]) <= 3:
        raise Unavailable("未取得可核查的引言承诺")
    targets = []
    for c in answer["claims"]:
        if not c["claim"].strip():
            raise Unavailable("引言承诺内容为空")
        targets.append(
            dict(
                claim=c["claim"],
                citation=evidence.locate(source.targets, c["block"], c["quote"]),
            )
        )
    return targets


def body_result(source, answer, targets, evidence, visuals):
    if answer["status"] != "ready" or not isinstance(answer["items"], dict):
        raise Unavailable("读者无法完成正文自查")
    if set(answer["items"]) != set(AXES):
        raise Unavailable("正文四项核查未齐")
    items = {}
    for axis in AXES:
        findings = []
        for f in answer["items"][axis]:
            cites = []
            for ref in f["references"]:
                if (ref["block"], ref["quote"]) in visuals:
                    cites.append(
                        evidence.figure(
                            ref["block"],
                            ref["quote"],
                            visuals[ref["block"], ref["quote"]],
                        )
                    )
                else:
                    cites.append(
                        evidence.locate(source.body, ref["block"], ref["quote"])
                    )
            if (
                f["level"] not in LEVELS
                or not cites
                or not f["question"].strip()
                or not f["action"].strip()
            ):
                raise Unavailable("正文分级、行动或证据缺失")
            findings.append(
                dict(
                    level=f["level"],
                    question=f["question"],
                    action=f["action"],
                    citations=cites,
                )
            )
        if not findings:
            raise Unavailable("正文核查缺项")
        items[axis] = findings
    return dict(status="ready", reason="", targets=targets, items=items)


def run_source(source, mode, reader, visuals=None):
    evidence = Evidence()
    if blocked(source.intro_check):
        intro = no_intro("引言未通过输入检查", source.paper_type)
    else:
        try:
            intro = intro_result(
                source, reader.read("v1", {"introduction": source.intro}), evidence
            )
        except (Unavailable, EvidenceError) as exc:
            intro = no_intro(str(exc), source.paper_type)
    if mode == "intro":
        body = no_body("not_requested", "本次只评引言")
    elif blocked(source.intro_check) or blocked(source.body_check):
        body = no_body("withheld", "引言或正文未通过输入检查")
    else:
        try:
            targets = targets_result(
                source,
                reader.read("claims", {"introduction": source.targets}),
                evidence,
            )
            payload = {
                "introduction": source.targets,
                "claims": [
                    {
                        "claim": v["claim"],
                        "block": v["citation"]["block"],
                        "quote": v["citation"]["quote"],
                    }
                    for v in targets
                ],
                "body": [
                    dict(block=k, section=source.sections.get(k, ""), text=v)
                    for k, v in source.body.items()
                ],
            }
            body = body_result(
                source, reader.read("risks", payload), targets, evidence, visuals or {}
            )
        except (Unavailable, EvidenceError) as exc:
            body = no_body("withheld", str(exc))
    result = dict(
        schema_version="1.0.0",
        mode=mode,
        source_id=source.ident,
        intro=intro,
        body=body,
        quality=dict(
            introduction=source.intro_check,
            body=source.body_check,
            citations=evidence.result(),
            billing=billing(reader.receipts),
        ),
    )
    return validate(result)


def review(manuscript, *, mode="intro", cache=None, offline=False):
    """Review one parsed JSON manuscript. offline=True only reads saved Batch answers."""
    source = prepare(manuscript, mode)
    reader = BatchReader(
        cache
        or os.environ.get(
            "PUBLICATION_REVIEW_CACHE", ROOT / "local/publication-review"
        ),
        offline,
    )
    return run_source(source, mode, reader)
