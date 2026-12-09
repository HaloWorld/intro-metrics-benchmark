"""Reselect failed body citations from verified excerpts of their original blocks."""

import re
from copy import deepcopy
from itertools import islice, pairwise

from .model import AXES, Evidence, EvidenceError
from .reader import Unavailable
from .source import excerpts, redact


def quote_choices(blocks, block, quote):
    text = blocks.get(block, "")
    if not text or not quote.strip() or "[redacted]" in quote or "[URL]" in quote:
        return []
    spans = excerpts(text)
    snippets = [text[a:b] for a, b in spans if b - a <= 600]
    if quote in text:
        # A phrase can straddle a numbered excerpt, or need the next clause for context.
        snippets.extend(
            text[a:d] for (a, _), (_, d) in pairwise(spans) if d - a <= 600
        )
        for match in islice(re.finditer(re.escape(quote), text), 4):
            start, end = match.span()
            left = re.search(r"(?:\S+\s+){1,8}$", text[max(0, start - 160) : start])
            right = re.match(r"(?:\s+\S+){1,8}", text[end : end + 160])
            snippets.append(
                text[
                    start - (len(left[0]) if left else 0) : end
                    + (right.end() if right else 0)
                ]
            )
        snippets = sorted((s for s in snippets if quote in s), key=len)
    else:
        # Rank suggestions only. Acceptance always uses the original exact-match verifier.
        words = set(re.findall(r"\w+", quote.casefold()))

        def overlap(s):
            return len(words.intersection(re.findall(r"\w+", s.casefold())))

        snippets = sorted(
            (s for s in snippets if overlap(s)), key=overlap, reverse=True
        )

    choices = []
    for snippet in dict.fromkeys(snippets):
        if len(snippet) > 600:
            continue
        try:
            Evidence().locate(blocks, block, snippet)
        except EvidenceError:
            continue
        choices.append(snippet)
        if len(choices) == 4:
            break
    return choices


def reselect_body_citations(answer, blocks, reader):
    if answer["status"] != "ready" or not answer["items"]:
        return answer, ""
    updated = deepcopy(answer)
    tasks, refs = [], []
    for axis in AXES:
        for finding in updated["items"][axis]:
            if not finding["question"].strip() or not finding["action"].strip():
                return answer, ""
            for ref in finding["references"]:
                block, quote = ref["block"], ref["quote"]
                try:
                    Evidence().locate(blocks, block, quote)
                    continue
                except EvidenceError:
                    choices = quote_choices(blocks, block, quote)
                if not choices:
                    return answer, f"{block} 没有可供重选的逐字唯一原文。"
                context = redact(finding["question"], [])
                if not context:
                    return answer, f"{block} 缺少可供重选的匿名核查问题。"
                task = {
                    "id": f"R{len(tasks) + 1}",
                    "block": block,
                    "finding": context,
                    "choices": choices,
                }
                if quote in blocks[block]:
                    task["original_quote"] = quote
                tasks.append(task)
                refs.append(ref)
    if not tasks:
        return answer, ""
    try:
        picks = reader.read("risk_citations", {"references": tasks})
    except Unavailable as exc:
        return answer, f"引文重选未完成。{exc}"
    for ref, task in zip(refs, tasks):
        pick = picks[task["id"]]
        if not pick:
            return answer, f"{task['block']} 的候选原文未获读者确认。"
        ref["quote"] = task["choices"][pick - 1]
    return updated, f"读者在原编号块中重新选取了 {len(tasks)} 条正文引文。"
