"""Experimental comparisons over derived syntax. Labels are supplied only to the evaluator."""

from __future__ import annotations

from typing import Any

COMP_VERBS = {"outperform", "surpass", "exceed", "beat", "improve"}
COMP_NOUNS = {"superiority", "improvement", "gain", "speedup", "advantage"}
GENERIC_HEADS = {
    "method",
    "technique",
    "algorithm",
    "approach",
    "system",
    "model",
    "baseline",
    "study",
    "work",
    "result",
    "state",
    "art",
    "sota",
    "hardware",
    "pipeline",
    "device",
}


def _subtree_tokens(tokens: list[dict[str, Any]], root_i: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    stack = [root_i]
    seen: set[int] = set()
    while stack:
        idx = stack.pop()
        if idx in seen or not (0 <= idx < len(tokens)):
            continue
        seen.add(idx)
        out.append(tokens[idx])
        stack.extend(tokens[idx].get("children", []))
    out.sort(key=lambda t: t["i"])
    return out


def _find_comparator_np(
    tokens: list[dict[str, Any]], pred: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """Traverse UD edges from a comparative predicate to find the comparator head token."""
    # Direct object: outperform <baselines>, surpass <capabilities>
    for ci in pred.get("children", []):
        c = tokens[ci]
        if c["dep"] in ("dobj", "obj"):
            # Unwrap "capabilities/performance of X"
            if c["lemma"].lower() in (
                "performance",
                "capability",
                "efficiency",
                "accuracy",
            ):
                for gci in c.get("children", []):
                    gc = tokens[gci]
                    if gc["dep"] == "prep" and gc["lemma"].lower() == "of":
                        for ggci in gc.get("children", []):
                            if tokens[ggci]["dep"] == "pobj":
                                return tokens[ggci], "dobj_of"
            return c, "dobj"

    # Prepositional comparator: improve on/upon/over X, better than X, gain ... over X
    for ci in pred.get("children", []):
        c = tokens[ci]
        if c["dep"] == "prep" and c["lemma"].lower() in (
            "over",
            "upon",
            "on",
            "than",
            "against",
            "to",
        ):
            for gci in c.get("children", []):
                if tokens[gci]["dep"] == "pobj":
                    return tokens[gci], f"prep_{c['lemma'].lower()}"
        # Trailing "compared to/with X" adverbial clause
        if c["dep"] in ("advcl", "prep") and c["lemma"].lower() in (
            "compare",
            "compared",
        ):
            for gci in c.get("children", []):
                gc = tokens[gci]
                if gc["dep"] == "prep" and gc["lemma"].lower() in ("to", "with"):
                    for ggci in gc.get("children", []):
                        if tokens[ggci]["dep"] == "pobj":
                            return tokens[ggci], "advcl_compared_to"

    return None, "missing_comparator"


def analyze_comparative_claims(ir: dict[str, Any]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    # Pre-index method terms & citations per paragraph (block_id) for same-paragraph resolution (I086)
    para_sentences: dict[str, list[dict[str, Any]]] = {}
    for s in ir["layer3_syntax"]:
        para_sentences.setdefault(s["block_id"], []).append(s)

    l4_asset_by_sent: dict[str, list[str]] = {}
    for e in ir["layer4_graph"]["edges"]:
        if e["type"] == "REFERS_TO_ASSET":
            sid = e["src"].split(":")[0]
            l4_asset_by_sent.setdefault(sid, []).append(e["dst"])

    for sent in ir["layer3_syntax"]:
        tokens = sent["tokens"]
        nc_by_head = {nc["head_token"]: nc for nc in sent["noun_chunks"]}
        sid = sent["sid"]
        bid = sent["block_id"]

        for tok in tokens:
            lemma = tok["lemma"].lower()
            is_comp = (
                (tok["pos"] == "VERB" and lemma in COMP_VERBS)
                or (tok["pos"] == "NOUN" and lemma in COMP_NOUNS)
                or (
                    tok["pos"] in ("ADJ", "ADV")
                    and lemma == "better"
                    and any(
                        tokens[c]["lemma"].lower() == "than"
                        for c in tok.get("children", [])
                    )
                )
            )
            if not is_comp:
                continue

            # Check if verb is actually a comparative frame (for 'improve', require on/upon/over or compared-to)
            comp_head, rel_kind = _find_comparator_np(tokens, tok)
            if lemma == "improve" and rel_kind == "dobj":
                # "improve the throughput" is not a comparative opponent frame unless there's also a prep over/than/compared-to
                has_prep = False
                for ci in tok.get("children", []):
                    c = tokens[ci]
                    if (
                        c["dep"] == "prep"
                        and c["lemma"].lower() in ("over", "upon", "on", "than")
                    ) or c["lemma"].lower() in ("compare", "compared"):
                        has_prep = True
                if not has_prep:
                    continue
            if (
                lemma in ("improvement", "gain", "speedup", "advantage")
                and comp_head is None
            ):
                continue

            # Determine subject polarity (author vs third-party, e.g. I035)
            subj_toks = [
                tokens[c]
                for c in tok.get("children", [])
                if tokens[c]["dep"] in ("nsubj", "nsubjpass")
            ]
            subj_text = (
                " ".join(t["text"] for t in _subtree_tokens(tokens, subj_toks[0]["i"]))
                if subj_toks
                else ""
            )
            # Check enclosing verb subject if tok is a noun/xcomp
            if not subj_text and tok["head"] >= 0:
                parent = tokens[tok["head"]]
                psubj = [
                    tokens[c]
                    for c in parent.get("children", [])
                    if tokens[c]["dep"] in ("nsubj", "nsubjpass")
                ]
                if psubj:
                    subj_text = " ".join(
                        t["text"] for t in _subtree_tokens(tokens, psubj[0]["i"])
                    )

            if comp_head is None:
                # e.g., I023 "analysisnstrated the superiority of our approach"
                findings.append(
                    {
                        "sid": sid,
                        "block_id": bid,
                        "predicate": tok["text"],
                        "predicate_offset": tok["char_start"],
                        "relation": rel_kind,
                        "comparator_np": None,
                        "resolution": "unresolved_missing_opponent",
                        "should_prompt": True,
                        "sentence": sent["text"],
                    }
                )
                continue

            # Inspect full extended NP subtree at comp_head
            nc = nc_by_head.get(comp_head["i"])
            sub = _subtree_tokens(tokens, comp_head["i"])
            ext_text = nc["extended_text"] if nc else " ".join(t["text"] for t in sub)
            has_cite = (
                bool(nc["citations"])
                if nc
                else any(
                    t["kind"] == "citation" or t.get("attached_citations") for t in sub
                )
            )
            has_relcl = (
                bool(nc["attached_clauses"])
                if nc
                else any(
                    tokens[c]["dep"] in ("relcl", "acl:relcl")
                    for c in comp_head.get("children", [])
                )
            )
            has_named_propn = any(
                t["pos"] == "PROPN"
                and t["text"].lower() not in ("state", "art", "sota")
                for t in (
                    tokens[
                        nc["extended_token_span"][0] : nc["extended_token_span"][1] + 1
                    ]
                    if nc
                    else sub
                )
            )
            is_generic_head = comp_head["lemma"].lower() in GENERIC_HEADS

            # Check same-paragraph explicit comparator citations / baseline lists (I086)
            same_para_cites = []
            for ps in para_sentences.get(bid, []):
                if ps["sid"] != sid and any(
                    k in ps["text"].lower()
                    for k in (
                        "comparison with",
                        "compared with",
                        "baseline",
                        "including",
                    )
                ):
                    for pt in ps["tokens"]:
                        if pt["kind"] == "citation" or pt.get("attached_citations"):
                            same_para_cites.append(ps["sid"])
                            break

            # Deterministic policy decision over structured tree features
            if not is_generic_head and has_named_propn:
                resolution, prompt = "named_opponent_in_np", False
            elif has_cite:
                resolution, prompt = "cited_in_extended_np", False
            elif has_named_propn:
                resolution, prompt = "named_entity_in_extended_np", False
            elif has_relcl:
                resolution, prompt = "prior_guarantee_in_relcl", False
            elif same_para_cites:
                resolution, prompt = (
                    f"same_para_antecedent({same_para_cites[0]})",
                    False,
                )
            elif l4_asset_by_sent.get(sid):
                resolution, prompt = f"linked_asset({l4_asset_by_sent[sid][0]})", False
            else:
                resolution, prompt = "unresolved_generic_opponent", True

            findings.append(
                {
                    "sid": sid,
                    "block_id": bid,
                    "predicate": tok["text"],
                    "predicate_offset": tok["char_start"],
                    "subject": subj_text,
                    "relation": rel_kind,
                    "comparator_np": ext_text,
                    "relcl": [c["text"] for c in nc["attached_clauses"]] if nc else [],
                    "resolution": resolution,
                    "should_prompt": prompt,
                    "sentence": sent["text"],
                }
            )
    return findings
