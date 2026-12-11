"""Public, single-manuscript API. Only the numbered introduction can produce a rank."""

from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from datetime import date

from . import rubric
from .aggregation import INTRO_RUNS, summarize
from .citations import reselect_body_citations
from .inputs import load_input
from .model import (
    AXES,
    INTRO,
    LEVELS,
    SCHEMA_VERSION,
    TIP,
    TYPES,
    Evidence,
    EvidenceError,
    quote_preview,
    validate,
)
from .progress import Progress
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
        "aggregation": summarize([None] * INTRO_RUNS, INTRO)[0],
    }


def no_body(status, why):
    return {"status": status, "reason": why, "targets": [], "items": None}


def introduction_for(source, reader, stage):
    # A saved assessment names the exact excerpts it read. Keep that request intact.
    if (
        source.joined_tails
        and not reader.has_cached(stage, {"introduction": source.intro})
        and reader.has_cached(stage, {"introduction": source.original_excerpts})
    ):
        return source.original_excerpts
    return source.intro


def selected_citations(source, blocks, ids, evidence):
    if not ids or len(ids) != len(set(ids)):
        evidence.fail("引言选句编号重复或缺失")
    groups, positions = {}, []
    for n in ids:
        key = f"I{n:04d}"
        if key not in blocks:
            evidence.fail(f"{key} 缺少可核的原文或编号")
        parent = source.joined_tails.get(key, key)
        groups.setdefault(parent, []).append(key)
        positions.append(parent)
    cites = []
    for parent, keys in groups.items():
        # Only join material the reader actually selected. A lone ambiguous tail fails.
        if len(keys) == 1 and keys[0] in source.joined_tails:
            key = keys[0]
            evidence.fail(
                f"{key} 引文“{quote_preview(blocks[key])}”在引言中重复。"
                f"评审只选了句尾，没有选中同一句的前半段 {parent}。"
            )
        quote = blocks[keys[0]] if len(keys) == 1 else source.intro[parent]
        cites.append(evidence.locate(source.intro, parent, quote, allow_redacted_block=True))
    order = {parent: i for i, parent in enumerate(groups, 1)}
    return cites, [order[parent] for parent in positions]


def intro_result(source, blocks, answer, evidence):
    if answer["recognized"]:
        raise Unavailable("读者认出稿件")
    if answer["unusable"]:
        raise Unavailable("读者无法可靠评定引言")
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
        cites, positions = selected_citations(
            source, blocks, raw["excerpt_ids"], evidence
        )
        if dim == "support" and len(cites) != len(positions):
            roles = {}
            for role, indices in answer["support_roles"].items():
                if len(set(indices)) != len(indices) or any(
                    not 1 <= i <= len(positions) for i in indices
                ):
                    raise Unavailable("引言证据角色的选句位置无效")
                roles[role] = list(dict.fromkeys(positions[i - 1] for i in indices))
            original["support_roles"] = roles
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
    if not rubric.accepts(source.intro_text, original):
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


def targets_result(source, blocks, answer, evidence):
    if answer["status"] != "ready" or not 1 <= len(answer["claims"]) <= 3:
        raise Unavailable("未取得可核查的引言承诺")
    targets = []
    errors_before = len(evidence.errors)
    for c in answer["claims"]:
        if not c["claim"].strip():
            raise Unavailable("引言承诺内容为空")
        block, quote = c["block"], c["quote"]
        parent = source.joined_tails.get(block, block)
        try:
            # A historical reference still has to occur inside the excerpt the reader saw.
            if block not in blocks or quote not in blocks[block]:
                evidence.locate(blocks, block, quote)
            citation = evidence.locate(
                source.intro, parent, quote, expand=blocks[block] == source.intro[parent]
            )
        except EvidenceError:
            continue
        targets.append({"claim": c["claim"], "citation": citation})
    evidence.raise_issues(errors_before, "引言承诺")
    return targets


def body_result(source, answer, targets, evidence):
    if answer["status"] != "ready" or not isinstance(answer["items"], dict):
        raise Unavailable("读者无法完成正文自查")
    if set(answer["items"]) != set(AXES):
        raise Unavailable("正文四项核查未齐")
    items = {}
    errors_before = len(evidence.errors)
    for axis in AXES:
        findings = []
        for f in answer["items"][axis]:
            if (
                f["level"] not in LEVELS
                or not f["references"]
                or not f["question"].strip()
                or not f["action"].strip()
            ):
                raise Unavailable("正文分级、行动或证据缺失")
            cites = []
            for ref in f["references"]:
                try:
                    cite = evidence.locate(source.body, ref["block"], ref["quote"], expand=True)
                except EvidenceError:
                    continue
                cites.append(cite)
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
    evidence.raise_issues(errors_before, "正文")
    return {"status": "ready", "reason": "", "targets": targets, "items": items}


def assess_intro(source, reader, evidence, progress):
    blocks = introduction_for(source, reader, "v1")
    reads = reader.read_intro({"introduction": blocks})
    runs, issues, checks = [], [], []
    seen = set()
    for number, read in enumerate(reads, 1):
        local = Evidence()
        result, issue = None, read.issue
        if not issue:
            try:
                result = intro_result(source, blocks, read.answer, local)
            except (Unavailable, EvidenceError, ValueError) as exc:
                issue = str(exc)
        if read.response_id:
            if read.response_id in seen:
                issue = "重复 response_id" + (f"。{issue}" if issue else "")
            seen.add(read.response_id)
        checks.append({"verified": local.text_count, "failed": len(local.errors)})
        local.errors = [f"引言第 {number} 轮　{message}" for message in local.errors]
        evidence.extend(local)
        issues.append(issue or None)
        runs.append(None if issue else result)
    scores = [[r["items"][d]["score"] for d in INTRO] if r else None for r in runs]
    aggregation, total, items = summarize(scores, INTRO)
    aggregation.update(run_issues=issues, citation_checks=checks)
    valid = aggregation["valid_runs"]
    if items is None:
        counts = Counter(issue for issue in issues if issue)
        why = "、".join(f"{count} 轮{reason}" for reason, count in counts.items())
        intro = no_intro(f"有效 {valid}/{INTRO_RUNS} 轮，未达到 3 轮出分要求。{why}", source.paper_type)
    else:
        intro = runs[aggregation["medoid_run"] - 1]
        intro["total"] = total
        for dim in INTRO:
            intro["items"][dim].update(items[dim])
    intro["aggregation"] = aggregation
    progress.finish("done" if items is not None else "withheld")
    progress.note(f"引言有效 {valid}/{INTRO_RUNS} 轮")
    return intro


def read_body(source, reader, evidence, progress):
    progress.start("提取引言承诺")
    blocks = introduction_for(source, reader, "claims")
    claims = reader.read("claims", {"introduction": blocks})
    targets = targets_result(source, blocks, claims, evidence)
    payload = {
        "introduction": blocks,
        "claims": claims["claims"],
        "body": [
            {"block": k, "section": source.sections.get(k, ""), "text": v}
            for k, v in source.body.items()
        ],
    }
    progress.start("核查正文")
    answer = reader.read("risks", payload)
    progress.finish("done")
    return targets, answer


def run_source(source, mode, reader, progress):
    evidence, body_evidence = Evidence(), Evidence()
    body_reader = Reader(reader.cache, reader.transport, reader.offline)
    body_progress = progress.branch()
    body_notes = list(source.body_check["notes"])
    intro_ok = not blocked(source.intro_check)
    body_ok = mode == "full" and intro_ok and not blocked(source.body_check)
    pending_intro = None
    answer = None

    # The executor starts a thread only for a full synchronous review. Claims
    # must pass their citation check before the dependent body request is sent.
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="review-intro") as worker:
        if intro_ok:
            progress.start("评估引言（4 轮独立复评）")
            if body_ok and reader.transport == "sync":
                pending_intro = worker.submit(
                    assess_intro, source, reader, evidence, progress
                )
            else:
                intro = assess_intro(source, reader, evidence, progress)
        else:
            intro = no_intro("引言未通过输入检查", source.paper_type)
        if body_ok:
            try:
                targets, answer = read_body(
                    source, body_reader, body_evidence, body_progress
                )
            except (Unavailable, EvidenceError) as exc:
                body_progress.finish("withheld")
                body = no_body("withheld", str(exc))
        if pending_intro is not None:
            intro = pending_intro.result()

    # The report and cached-only citation repair consume receipts in their
    # logical order, independently of which response arrived first.
    receipts = reader.receipts + body_reader.receipts
    if mode == "intro":
        body = no_body("not_requested", "本次只评引言")
    elif not body_ok:
        body = no_body("withheld", "引言或正文未通过输入检查")
    elif answer is not None:
        citation_note = ""
        try:
            cached_review = any(r["stage"] == "risks" for r in receipts) and all(
                r["origin"] == "cache" for r in receipts
            )
            old_count = len(body_reader.receipts)
            answer, citation_note = reselect_body_citations(
                answer, source.body, body_reader, body_progress, allow_request=cached_review
            )
            if citation_note:
                body_notes.append(citation_note)
            if len(body_reader.receipts) > old_count:
                body_notes.append(
                    f"沿用原正文请求 {receipts[-1]['request_sha256']} 的评审发现。"
                    "本次正文计费回执对应引文重选。"
                )
                # Only a fully cached review can make the extra selection request.
                receipts[-1] = body_reader.receipts[-1]
            body_progress.start("核验正文引文")
            body = body_result(source, answer, targets, body_evidence)
            body_progress.finish("done")
        except (Unavailable, EvidenceError) as exc:
            body_progress.finish("withheld")
            reason = str(exc)
            if isinstance(exc, EvidenceError) and citation_note:
                reason += "\n" + citation_note
            body = no_body("withheld", reason)
    evidence.extend(body_evidence)
    if evidence.context_notes:
        body_notes.extend(dict.fromkeys(evidence.context_notes))
        progress.note(f"已用同段原文补全 {len(evidence.context_notes)} 处短引")
    result = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": date.today().isoformat(),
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
    progress=None,
):
    """Review a local path (including a LaTeX main file), public URL/ID, text or dict.

    mode="full" also reviews body risks. anonymity="strict" screens the original
    input. offline=True uses previously saved documents and reader receipts only.
    Repeating a cached full review can make one request for failed body citations.
    An optional progress(message) callback receives the stages that actually run.
    """
    if mode not in ("intro", "full") or anonymity not in ("author", "strict"):
        raise ValueError("请选择有效的 mode 和 anonymity")
    directory = cache_dir(cache)
    reader = Reader(directory, transport, offline)
    notify = progress if isinstance(progress, Progress) else Progress(progress)
    notify.start("读取稿件")
    paper = load_input(manuscript, mode, directory, offline)
    notify.start("检查并编号原文")
    source = prepare(paper, mode, anonymity)
    return run_source(source, mode, reader, notify)
