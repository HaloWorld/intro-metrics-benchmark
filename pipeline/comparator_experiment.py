"""Experimental comparisons over derived syntax. Labels are supplied only to the evaluator."""

from __future__ import annotations

import re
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
PROCEDURE_HEADS = {
    "finetuning",
    "tuning",
    "training",
    "retraining",
    "interpolation",
    "sampling",
    "search",
    "regression",
    "pooling",
    "averaging",
}
GENERIC_MODIFIERS = {
    "other",
    "current",
    "existing",
    "previous",
    "recent",
    "prior",
    "standard",
    "traditional",
    "conventional",
    "baseline",
    "popular",
    "alternative",
    "generic",
    "strong",
    "good",
    "best",
    "new",
    "different",
    "various",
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

    def children(token):
        return [tokens[i] for i in token["children"]]

    def prep_object(governor, prepositions):
        for prep in children(governor):
            lemma = prep["lemma"].lower()
            if prep["dep"] == "prep" and lemma in prepositions:
                for child in children(prep):
                    if child["dep"] == "pobj":
                        return child, lemma
        return None, None

    direct = next((c for c in children(pred) if c["dep"] in ("dobj", "obj")), None)
    # In "outperforms TD3 over three epochs", the opponent is the direct object.
    if direct and pred["lemma"].lower() in COMP_VERBS - {"improve"}:
        if direct["lemma"].lower() in {
            "performance",
            "capability",
            "efficiency",
            "accuracy",
        }:
            opponent, _ = prep_object(direct, {"of"})
            if opponent:
                return opponent, "dobj_of"
        return direct, "dobj"
    governors = [pred, direct] if direct else [pred]
    # A trailing comparison can modify the predicate or its measured quantity.
    for governor in governors:
        for modifier in children(governor):
            if modifier["dep"] in ("advcl", "prep", "acl") and modifier[
                "lemma"
            ].lower() in ("compare", "compared"):
                opponent, prep = prep_object(modifier, {"to", "with"})
                if opponent:
                    return opponent, "compared_" + prep

    prepositions = {"over", "upon", "than", "against"}
    if direct is None:
        prepositions.add("on")
    for governor in governors:
        opponent, prep = prep_object(governor, prepositions)
        if opponent:
            return opponent, "prep_" + prep
    if direct:
        return direct, "dobj"

    return None, "missing_comparator"


def analyze_comparative_claims(ir: dict[str, Any]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    block_text = {b["block_id"]: b["text"] for b in ir["layer1_structure"]["blocks"]}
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
            if lemma == "improve" and rel_kind in {
                "dobj",
                "dobj_of",
                "missing_comparator",
            }:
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
                # e.g., I023 "demonstrated the superiority of our approach"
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
            phrase = (
                tokens[nc["extended_token_span"][0] : nc["extended_token_span"][1] + 1]
                if nc
                else sub
            )
            ext_text = block_text[bid][phrase[0]["char_start"] : phrase[-1]["char_end"]]
            has_cite = (
                bool(nc["citations"])
                if nc
                else any(
                    t["kind"] == "citation" or t.get("attached_citations") for t in sub
                )
            )
            modifiers = nc["attached_clauses"] if nc else []
            has_cited_modifier = any(
                tokens[clause["head_token"]]["head"] == comp_head["i"]
                and tokens[clause["head_token"]]["lemma"].lower()
                in {"base", "introduce", "propose", "describe"}
                and any(
                    t["kind"] == "citation" or t.get("attached_citations")
                    for t in tokens[
                        clause["token_span"][0] : clause["token_span"][1] + 1
                    ]
                )
                for clause in modifiers
            )
            has_relcl = any(
                c["dep"] in {"relcl", "acl:relcl"}
                and tokens[c["head_token"]]["lemma"].lower()
                in {
                    "show",
                    "guarantee",
                    "prove",
                    "establish",
                    "achieve",
                    "converge",
                    "bound",
                }
                for c in modifiers
            )
            has_named_propn = any(
                t["pos"] == "PROPN"
                and t["text"].lower() not in ("state", "art", "sota")
                and not re.fullmatch(r"[A-Z][A-Z0-9]+s", t["text"])
                for t in phrase
            )
            is_generic_head = comp_head["lemma"].lower() in GENERIC_HEADS
            specific_procedure = comp_head["lemma"].lower() in PROCEDURE_HEADS and any(
                t["head"] == comp_head["i"]
                and t["dep"] in {"amod", "compound"}
                and t["lemma"].lower() not in GENERIC_MODIFIERS
                for t in phrase
            )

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
            elif has_cited_modifier:
                resolution, prompt = "cited_comparator_modifier", False
            elif specific_procedure:
                resolution, prompt = "specified_procedure", False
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
