"""Public, single-manuscript API. Only the numbered introduction can produce a rank."""

from . import rubric
from .citations import reselect_body_citations
from .inputs import load_input
from .model import (
    AXES,
    INTRO,
    LEVELS,
    TIP,
    TYPES,
    Evidence,
    EvidenceError,
    validate,
)
from .reader import Reader, Unavailable, billing
from .source import blocked, prepare
from .storage import cache_dir


def no_intro(why, typ):
    return {
        "status": "withheld",
        "reason": why,
        "claim": "",
        "total": None,
        "paper_type": typ,
        "mechanism_tip": "",
        "items": None,
    }


def no_body(status, why):
    return {"status": status, "reason": why, "targets": [], "items": None}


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
        items[dim] = {
            "score": raw["level"],
            "reservation": answer["reservations_zh"][dim],
            "revision": answer["revisions"][dim],
            "citations": cites,
        }
    # Use the original half-step, main-claim, scope/result and unique-quote acceptance rules.
    if not rubric.accepts("\n\n".join(source.intro.values()), original):
        raise Unavailable("编号 V1 原量表的半分、范围或选句检查未通过")
    return {
        "status": "ready",
        "reason": "",
        "claim": answer["main_claim_zh"],
        "paper_type": typ,
        "total": sum(v["score"] for v in items.values()),
        "mechanism_tip": TIP if typ != "method" else "",
        "items": items,
    }


def targets_result(source, answer, evidence):
    if answer["status"] != "ready" or not 1 <= len(answer["claims"]) <= 3:
        raise Unavailable("未取得可核查的引言承诺")
    targets = []
    for c in answer["claims"]:
        if not c["claim"].strip():
            raise Unavailable("引言承诺内容为空")
        targets.append(
            {
                "claim": c["claim"],
                "citation": evidence.locate(source.targets, c["block"], c["quote"]),
            }
        )
    return targets


def body_result(source, answer, targets, evidence):
    if answer["status"] != "ready" or not isinstance(answer["items"], dict):
        raise Unavailable("读者无法完成正文自查")
    if set(answer["items"]) != set(AXES):
        raise Unavailable("正文四项核查未齐")
    items = {}
    for axis in AXES:
        findings = []
        for f in answer["items"][axis]:
            cites = [
                evidence.locate(source.body, ref["block"], ref["quote"])
                for ref in f["references"]
            ]
            if (
                f["level"] not in LEVELS
                or not cites
                or not f["question"].strip()
                or not f["action"].strip()
            ):
                raise Unavailable("正文分级、行动或证据缺失")
            findings.append(
                {
                    "level": f["level"],
                    "question": f["question"],
                    "action": f["action"],
                    "citations": cites,
                }
            )
        if not findings:
            raise Unavailable("正文核查缺项")
        items[axis] = findings
    return {"status": "ready", "reason": "", "targets": targets, "items": items}


def run_source(source, mode, reader, citation_reader=None):
    evidence = Evidence()
    body_notes = list(source.body_check["notes"])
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
                    {"block": k, "section": source.sections.get(k, ""), "text": v}
                    for k, v in source.body.items()
                ],
            }
            answer = reader.read("risks", payload)
            if citation_reader is not None:
                if [r["stage"] for r in reader.receipts] == ["v1", "claims", "risks"]:
                    answer, note = reselect_body_citations(
                        answer, source.body, citation_reader
                    )
                    if note:
                        body_notes.append(note)
                else:
                    body_notes.append("引文重选需要同一稿件已有的三份评审回执。")
            body = body_result(source, answer, targets, evidence)
        except (Unavailable, EvidenceError) as exc:
            body = no_body("withheld", str(exc))
    receipts = reader.receipts
    if citation_reader is not None and citation_reader.receipts:
        # The initial review is cache-only on a reselection run. Account for its
        # two upstream stages and the actual risks request made on this run.
        body_notes.append(
            f"沿用原正文请求 {receipts[-1]['request_sha256']} 的评审发现。"
            "本次正文计费回执对应引文重选。"
        )
        receipts = [*receipts[:-1], *citation_reader.receipts]
    result = {
        "schema_version": "1.0.1",
        "mode": mode,
        "source_id": source.ident,
        "intro": intro,
        "body": body,
        "quality": {
            "introduction": source.intro_check,
            "body": {**source.body_check, "notes": body_notes},
            "citations": evidence.result(),
            "billing": billing(receipts),
        },
    }
    return validate(result)


def review(
    manuscript,
    *,
    mode="intro",
    anonymity="author",
    transport="sync",
    cache=None,
    offline=False,
    reselect_citations=False,
):
    """Review a local path, public paper URL/ID, introduction text or manuscript dict.

    mode="full" also reviews body risks. anonymity="strict" screens the original
    input. offline=True uses previously saved documents and reader receipts only.
    reselect_citations=True reuses a cached full review and asks the reader only
    to reselect failed body citations. It can make one additional request.
    """
    if mode not in ("intro", "full") or anonymity not in ("author", "strict"):
        raise ValueError("请选择有效的 mode 和 anonymity")
    if reselect_citations and mode != "full":
        raise ValueError("正文引文重选需要 --mode full")
    directory = cache_dir(cache)
    cache_only = offline or reselect_citations
    reader = Reader(directory, transport, cache_only)
    source = prepare(
        load_input(manuscript, mode, directory, cache_only), mode, anonymity
    )
    citation_reader = (
        Reader(directory, transport, offline) if reselect_citations else None
    )
    return run_source(source, mode, reader, citation_reader)
