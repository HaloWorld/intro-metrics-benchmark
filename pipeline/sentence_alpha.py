"""Frozen Stage 4 text-only sentence factors. No review or cohort fields are inputs."""

import math
import re
from collections import Counter, defaultdict
from functools import partial
from statistics import fmean

from . import alpha_factors as old

USC = "unsupported_strong_claim_share"
LONG = "long_sentence_share"
OLD = (
    "booster_density",
    "hedge_density",
    USC,
    "undefined_acronym_rate",
    "unexplained_method_term_rate",
    "adj_sent_overlap_mean",
    "adj_sent_overlap_min",
    "mean_dep_distance",
    "mean_tree_depth",
    LONG,
    "root_subject_distance",
    "comparison_sentence_share",
    "comparator_prompt_rate",
)
IR = (
    "author_unsupported_claim",
    "background_unsupported_claim",
    "cross_sent_unsupported_claim",
    "unanchored_quant_claim",
    "novel_term_unexplained",
    "sentence_complexity_score",
    "sentence_rel_pos",
    "unqualified_comparison",
    "unbounded_scope_claim",
)
ABSOLUTES = set("all every always never first only guarantee eliminate solve universally".split())
COMPARE = set(
    "outperform surpass exceed improve beat dominate superior better faster reduce".split()
)
SELF_SUBJECT = re.compile(
    r"\b(?:this|our) (?:paper|work|study|approach|method|model|algorithm|framework|result)s?\b",
    re.I,
)
COUNTERPART = re.compile(
    r"\b(?:than|versus|vs\.?|relative to|compared (?:to|with)|over (?:the |a )?baseline)\b", re.I
)
DEFINES = re.compile(
    r"\b(?:called|termed|denotes?|defined as|refers? to|stands? for|we call)\b", re.I
)
QUOTED = re.compile(r'["“]([^"”\n]{2,64})["”]')
COINED = re.compile(
    r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z]{2,}[a-z][A-Za-z0-9]*|[A-Za-z]{2,}-[A-Z][A-Za-z0-9]*)\b"
)
CLAUSES = {"advcl", "relcl", "acl:relcl", "ccomp", "xcomp"}


def as_results(sentences, columns, family):
    results = {}
    for name, values in columns.items():
        spans = [
            dict(sid=s["sid"], block_id=s["block_id"], char_span=s["char_span"], score=float(v))
            for s, v in zip(sentences, values, strict=True)
        ]
        results[name] = old.FactorResult(
            fmean(v["score"] for v in spans) if spans else None, spans, family, -1
        )
    return results


def term_risk(s, seen, citations):
    """Count each canonical term once, binding explanations to its occurrence."""
    tokens, text = s["tokens"], s["text"]
    start = s["char_span"][0]
    candidates = []
    for chunk in s["noun_chunks"]:
        lo, hi = chunk["base_token_span"]
        head = tokens[chunk["head_token"]]
        mods = [
            t
            for t in tokens[lo : hi + 1]
            if t["kind"] == "word" and t["dep"] == "compound" and t["head"] == head["i"]
        ]
        if mods and head["kind"] == "word" and head["pos"] in {"NOUN", "PROPN"}:
            term = " ".join(t["lemma"].lower() for t in [*mods, head])
            candidates.append(
                (
                    mods[0]["char_start"] - start,
                    head["char_end"] - start,
                    term,
                    1 + math.log1p(len(mods)),
                    bool(chunk["citations"]),
                )
            )
    for pattern, weight in ((QUOTED, 2.0), (COINED, 2.5)):
        for match in pattern.finditer(text):
            term = (match[1] if pattern is QUOTED else match[0]).casefold()
            candidates.append((*match.span(), term, weight, False))
    risks = []
    for lo, hi, term, weight, cited in sorted(candidates):
        if term in seen:
            continue
        seen.add(term)
        attached = [
            t for t in tokens if t["char_start"] < start + hi and start + lo < t["char_end"]
        ]
        apposition = any(
            t["dep"] == "appos" or any(tokens[j]["dep"] == "appos" for j in t["children"])
            for t in attached
        )
        around = text[max(0, lo - 24) : lo] + " TERM " + text[hi : hi + 36]
        parenthetical = bool(
            re.match(r"\s*\([^)]{2,100}\)", text[hi:])
            or (text[:lo].rstrip().endswith("(") and text[hi:].lstrip().startswith(")"))
        )
        adjacent_cite = any(0 <= c["char_span"][0] - (start + hi) <= 3 for c in citations)
        if not (cited or adjacent_cite or apposition or parenthetical or DEFINES.search(around)):
            risks.append(weight)
    return math.log1p(sum(risks))


def evaluate_ir(ir, content):
    d = old._Intro(ir, content)
    sentences = list(d.sentences.values())
    blocks = defaultdict(list)
    for i, s in enumerate(sentences):
        blocks[s["block_id"]].append(i)
    support = Counter(e["sid"] for kind in ("citation", "asset_ref") for e in d.events[kind])
    citations = defaultdict(list)
    for e in d.events["citation"]:
        citations[e["sid"]].append(e)
    quantities = Counter(q["sid"] for q in ir["layer2_entities"]["quant_values"])
    comparison = {e["sid"] for kind in ("comparison_cue", "comparator") for e in d.events[kind]}
    depths = old.syntax(d)["mean_tree_depth"][1]
    values = {k: [] for k in IR}
    seen = set()
    for i, s in enumerate(sentences):
        tokens, sid, bid = s["tokens"], s["sid"], s["block_id"]
        words = [t for t in tokens if t["kind"] == "word"]
        lemmas = [t["lemma"].lower() for t in words]
        author = old.author_predicate(
            tokens, {t["lemma"].lower() for t in words if t["pos"] == "VERB"}
        )
        author = author or any(
            t["dep"].startswith("nsubj")
            and SELF_SUBJECT.search(
                " ".join(tokens[j]["text"] for j in sorted([t["i"], *t["children"]]))
            )
            for t in words
        )
        comparative = sum(
            t["tag"] in {"JJR", "RBR"} or t["lemma"].lower() in COMPARE for t in words
        )
        comparative = max(comparative, int(sid in comparison))
        absolute = sum(t in ABSOLUTES for t in lemmas)
        boost = sum(t["lemma"].lower() in old.BOOSTERS or t["tag"] in {"JJS", "RBS"} for t in words)
        asserted = int(author and bool(set(lemmas) & old.RESULT_VERBS))
        strength = math.log1p(absolute + boost + comparative + 0.5 * asserted)
        limit = sum(
            t["tag"] == "MD" or t["lemma"].lower() in old.HEDGES for t in words
        ) + old.conditional(tokens)
        claim = strength / (1 + limit)
        here = support[sid]
        nearby = sum(
            support[sentences[j]["sid"]]
            for j in (i - 1, i + 1)
            if 0 <= j < len(sentences) and sentences[j]["block_id"] == bid
        )
        anchored_block = any(support[sentences[j]["sid"]] for j in blocks[bid])
        quantitative = (
            math.log1p(quantities[sid]) * (1 + claim)
            if (asserted or comparative) and not anchored_block
            else 0
        )
        arcs = [abs(t["i"] - t["head"]) for t in tokens if t["head"] >= 0 and t["dep"] != "punct"]
        complexity = sum(
            math.log1p(z)
            for z in (
                len(tokens) / 20,
                depths[sid] / 4,
                sum(t["dep"] in CLAUSES for t in tokens),
                max(arcs, default=0) / 10,
            )
        )
        scores = (
            author * claim / (1 + 2 * here),
            (not author) * claim / (1 + 2 * here),
            claim / (1 + 2 * here + nearby),
            quantitative,
            term_risk(s, seen, citations[sid]),
            complexity,
            d.positions[sid],
            math.log1p(comparative)
            / (1 + limit + 2 * here + 2 * bool(COUNTERPART.search(s["text"]))),
            math.log1p(absolute) / (1 + limit + 2 * here),
        )
        for name, score in zip(IR, scores, strict=True):
            values[name].append(score)
    return as_results(sentences, values, "refined_ir")


def _single(name, ir, content):
    return evaluate_ir(ir, content)[name]


REGISTRY = {k: partial(_single, k) for k in IR}
