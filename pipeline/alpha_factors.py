"""Fixed Stage 3 research factors. REGISTRY[name](ir, content) is a pure function."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import partial
from itertools import pairwise
from math import comb
from statistics import fmean, pstdev

from . import factors


@dataclass
class FactorResult:
    doc_value: float | None
    span_scores: list[dict]
    family: str
    direction: int


def mean(values):
    return fmean(values) if values else None


ratio = factors.proportion


class _Intro:
    """Shared, document-local inputs for both individual and batch evaluation."""

    def __init__(self, ir, content):
        self.ir = ir
        baseline = factors.extract(ir, content)
        self.base = baseline["factors"]
        self.events = defaultdict(list)
        for event in baseline["evidence"]:
            self.events[event["kind"]].append(event)
        structure = ir["layer1_structure"]
        self.body = [b for b in structure["blocks"] if b["type"] in ("paragraph", "list_item")]
        ids = {b["block_id"] for b in self.body}
        syntax = {s["sid"]: s for s in ir["layer3_syntax"]}
        self.sentences = {
            s["sid"]: {**s, **syntax[s["sid"]]} for s in structure["sentences"] if s["block_id"] in ids
        }
        self.positions = {
            sid: i / max(1, len(self.sentences) - 1) for i, sid in enumerate(self.sentences)
        }

    def first(self, sids):
        return min((self.positions[s] for s in sids if s in self.positions), default=None)


def structure(d):
    result = {
        name: d.base[name]
        for name in (
            "words",
            "sentences",
            "paragraphs",
            "list_items",
            "figures",
            "tables",
            "inline_math_per_1k",
            "display_math_per_1k",
        )
    }
    lengths = [len(b["text"].split()) for b in d.body if b["type"] == "paragraph"]
    contribution = {e["sid"] for e in d.events["list_item"] if e["contribution"]}
    for sid, s in d.sentences.items():
        if re.search(
            r"\b(?:(?:our|main|key)\s+(?:\w+\s+)?contributions?\b|"
            r"contributions?\s+(?:are|include)|in summary\b|to summarize\b)",
            s["text"],
            re.IGNORECASE,
        ):
            contribution.add(sid)
    result.update(
        avg_para_words=mean(lengths),
        para_length_cv=ratio(pstdev(lengths), mean(lengths)) if lengths else None,
        has_contribution_list=d.base["contribution_list"],
        contribution_pos=d.first(contribution),
        first_figure_pos=d.first(e["sid"] for e in d.events["asset_ref"]),
    )
    return result


FIRST_PERSON = {"we", "our", "us", "ours", "ourselves", "i", "my", "me", "mine", "myself"}
PROPOSALS = {"propose", "present", "introduce", "design", "develop", "show"}
RESULT_VERBS = {
    "show",
    "find",
    "observe",
    "demonstrate",
    "prove",
    "establish",
    "achieve",
    "obtain",
    "outperform",
    "confirm",
    "indicate",
    "conclude",
    "report",
    "reveal",
}


def author_predicate(tokens, verbs):
    """First-person subject or a subject owned by 'our', including coordinated verbs."""
    for token in tokens:
        if token["pos"] != "VERB" or token["lemma"].lower() not in verbs:
            continue
        verb = token
        while True:
            subjects = [
                tokens[i]
                for i in verb["children"]
                if tokens[i]["dep"] in {"nsubj", "nsubjpass", "nsubj:pass"}
            ]
            if subjects:
                if any(
                    s["text"].lower() in {"we", "i"}
                    or any(tokens[i]["text"].lower() in {"our", "my"} for i in s["children"])
                    for s in subjects
                ):
                    return True
                break
            if verb["dep"] != "conj" or verb["head"] < 0:
                break
            verb = tokens[verb["head"]]
    return False


def discourse(d):
    first = d.first(sid for sid, s in d.sentences.items() if author_predicate(s["tokens"], PROPOSALS))
    gap = d.base["first_gap_position"]
    stances = [
        any(t["text"].lower() in FIRST_PERSON for t in s["tokens"]) for s in d.sentences.values()
    ]
    return dict(
        first_gap_pos=gap,
        gap_sentence_share=d.base["gap_sentence_share"],
        first_author_stance_pos=first,
        gap_before_proposal=(gap < first) if None not in (gap, first) else None,
        author_stance_share=mean(stances),
    )


BOOSTERS = {
    "clearly",
    "obviously",
    "undoubtedly",
    "always",
    "never",
    "universally",
    "definitely",
    "unprecedented",
    "unrivaled",
    "unparalleled",
    "optimal",
}
HEDGES = {
    "possibly",
    "probably",
    "apparently",
    "typically",
    "generally",
    "roughly",
    "approximately",
    "seem",
    "appear",
    "suggest",
    "likely",
    "potentially",
}
SCOPE_NOUNS = {
    "condition",
    "assumption",
    "setting",
    "dataset",
    "benchmark",
    "task",
    "regime",
    "scenario",
    "case",
    "domain",
    "constraint",
}


def conditional(tokens):
    for t in tokens:
        if t["dep"] == "advcl":
            return True
        if t["dep"] == "prep":
            prep = t["lemma"].lower()
            if prep in {"under", "within", "given"} or (
                prep in {"on", "in", "for"}
                and any(tokens[i]["lemma"].lower() in SCOPE_NOUNS for i in t["children"])
            ):
                return True
    return False


def claims(d):
    support = {e["sid"] for kind in ("citation", "asset_ref") for e in d.events[kind]}
    comparison = {e["sid"] for kind in ("comparison_cue", "comparator") for e in d.events[kind]}
    boosters, hedges, unsupported, conditions = {}, {}, {}, []
    total_b = total_h = 0
    for sid, s in d.sentences.items():
        tokens = s["tokens"]
        b = sum(t["tag"] in {"JJS", "RBS"} or t["lemma"].lower() in BOOSTERS for t in tokens)
        h = sum(t["tag"] == "MD" or t["lemma"].lower() in HEDGES for t in tokens)
        total_b += b
        total_h += h
        words = max(1, len(s["text"].split()))
        boosters[sid], hedges[sid] = 1000 * b / words, 1000 * h / words
        condition = conditional(tokens)
        unsupported[sid] = (b > 0 or sid in comparison) and sid not in support and not condition
        if author_predicate(tokens, RESULT_VERBS):
            conditions.append(condition)
    words = d.base["words"]
    return dict(
        quantities_per_1k=ratio(1000 * d.base["quantities"], words),
        quantity_support_share=d.base["quantity_support_share"],
        booster_density=(ratio(1000 * total_b, words), boosters),
        hedge_density=(ratio(1000 * total_h, words), hedges),
        unsupported_strong_claim_share=(mean(unsupported.values()), unsupported),
        claim_condition_share=mean(conditions),
    )


ACRONYM = re.compile(r"\b([A-Z][A-Z0-9]{1,11})s?\b")
DEFINITION = re.compile(
    r"\b(?:called|termed|defined?|denotes?|refers? to|stands? for|we call)\b|\([^)]+\)", re.IGNORECASE
)
CORE_POS = {"NOUN", "PROPN", "VERB", "ADJ", "ADV"}


def expanded_at(text, start, end, acronym):
    """Long form immediately before (ABC), matching initials from the right."""
    if not re.match(r"\s*\)", text[end:]) or not text[:start].rstrip().endswith("("):
        return False
    prefix = re.split(r"[.;:!?()]", text[:start].rstrip()[:-1])[-1]
    words = re.findall(r"[A-Za-z0-9]+", prefix)[-min(len(acronym) * 2, len(acronym) + 5) :]
    letters = list(acronym.lower())
    for word in reversed(words):
        if word[0].lower() == letters[-1]:
            letters.pop()
            if not letters:
                return True
        elif word.lower() not in {"of", "for", "and", "the", "in", "to", "with", "a", "on"}:
            break
    return False


def terminology(d):
    first_acronym, unexplained_acronyms = {}, Counter()
    mentions = defaultdict(list)
    heads_by_block, core = defaultdict(set), {}
    explanation = {e["sid"] for e in d.events["citation"]}
    for sid, s in d.sentences.items():
        tokens = s["tokens"]
        if DEFINITION.search(s["text"]):
            explanation.add(sid)
        core[sid] = {t["lemma"].lower() for t in tokens if t["kind"] == "word" and t["pos"] in CORE_POS}
        for token in tokens:
            if token["kind"] != "word":
                continue
            for match in ACRONYM.finditer(token["text"]):
                term = match[1]
                if term not in first_acronym:
                    start = token["char_start"] - s["char_span"][0]
                    defined = expanded_at(s["text"], start + match.start(), start + match.end(), term)
                    first_acronym[term] = defined
                    unexplained_acronyms[sid] += not defined
        for chunk in s["noun_chunks"]:
            head = tokens[chunk["head_token"]]
            if head["kind"] != "word" or head["pos"] not in {"NOUN", "PROPN"}:
                continue
            heads_by_block[s["block_id"]].add(head["lemma"].lower())
            lo, hi = chunk["base_token_span"]
            compounds = [
                t["lemma"].lower()
                for t in tokens[lo : hi + 1]
                if t["kind"] == "word" and t["dep"] == "compound" and t["head"] == head["i"]
            ]
            if compounds:
                mentions[" ".join([*compounds, head["lemma"].lower()])].append(sid)
    repeated = {term: set(sids) for term, sids in mentions.items() if len(sids) >= 2}
    # The Layer 2 count includes headings. Count actual mentions in body sentences.
    for term in d.ir["layer2_entities"]["method_terms"]:
        sids = set(term["sids"]) & d.sentences.keys()
        pattern = re.compile(r"\b" + re.escape(term["term"]) + r"\b")
        if sum(len(pattern.findall(d.sentences[s]["text"])) for s in sids) >= 2:
            repeated[term["term"]] = sids
    opaque = [sids for sids in repeated.values() if not sids & explanation]
    method_risk = Counter(sid for sids in opaque for sid in sids)

    overlap = {}
    for previous, current in pairwise(d.sentences):
        shared, union = core[previous] & core[current], core[previous] | core[current]
        if union:
            overlap[current] = len(shared) / len(union)
    breaks = {sid: 1 - value for sid, value in overlap.items()}
    paras = [b["block_id"] for b in d.body if b["type"] == "paragraph"]
    continuity = [bool(heads_by_block[a] & heads_by_block[b]) for a, b in pairwise(paras)]
    ending = {e["block_id"] for e in d.events["list_item"] if e["contribution"]}
    if not ending and paras:
        ending = {paras[-1]}
    earlier, final = set(), set()
    reached = False
    for b in d.body:
        if b["block_id"] in ending:
            reached = True
            final.update(heads_by_block[b["block_id"]])
        elif not reached:
            earlier.update(heads_by_block[b["block_id"]])
    return dict(
        undefined_acronym_rate=(
            ratio(sum(unexplained_acronyms.values()), len(first_acronym)),
            {sid: unexplained_acronyms[sid] for sid in d.sentences} if first_acronym else {},
        ),
        unexplained_method_term_rate=(
            ratio(len(opaque), len(repeated)),
            {sid: method_risk[sid] for sid in d.sentences} if repeated else {},
        ),
        adj_sent_overlap_mean=(mean(overlap.values()), breaks),
        adj_sent_overlap_min=(min(overlap.values(), default=None), breaks),
        adj_para_entity_continuity=mean(continuity),
        ending_term_coverage=ratio(len(earlier & final), len(final)),
    )


def syntax(d):
    mdd, depth, long, subject = {}, {}, {}, {}
    distances, np_lengths, subjects, passive = [], [], [], []
    for sid, s in d.sentences.items():
        tokens = s["tokens"]
        arcs = [abs(t["i"] - t["head"]) for t in tokens if t["head"] >= 0]
        if arcs:
            mdd[sid] = mean(arcs)
            distances.extend(arcs)
        # Root depth is zero. Reuse the depth of each previously visited ancestor.
        depths = {-1: -1}
        for t in tokens:
            i, path = t["i"], []
            while i not in depths:
                path.append(i)
                i = tokens[i]["head"]
            for j in reversed(path):
                depths[j] = depths[tokens[j]["head"]] + 1
        depth[sid] = max(depths.values())
        long[sid] = len(tokens) > 40
        passive.append(
            any(t["dep"] in {"nsubjpass", "auxpass", "nsubj:pass", "aux:pass"} for t in tokens)
        )
        rootsubs = [
            abs(t["i"] - t["head"])
            for t in tokens
            if t["dep"] in {"nsubj", "nsubjpass", "nsubj:pass", "csubj"}
            and t["head"] >= 0
            and tokens[t["head"]]["dep"] == "ROOT"
        ]
        if rootsubs:
            subjects.extend(rootsubs)
            subject[sid] = mean(rootsubs)
        np_lengths.extend(b - a + 1 for a, b in (nc["extended_token_span"] for nc in s["noun_chunks"]))
    return dict(
        mean_dep_distance=(mean(distances), mdd),
        mean_tree_depth=(mean(depth.values()), depth),
        long_sentence_share=(mean(long.values()), long),
        mean_np_length=mean(np_lengths),
        root_subject_distance=(mean(subjects), subject),
        passive_voice_share=mean(passive),
    )


def citations(d):
    cite_by_id = {c["id"]: c for c in d.ir["layer2_entities"]["citations"]}
    counts = Counter()
    integral = 0
    body_ids = {b["block_id"] for b in d.body}
    for e in d.events["citation"]:
        if e["block_id"] in body_ids:
            counts[e["block_id"]] += 1
            integral += cite_by_id[e["ref"]]["style"] == "integral"
    values = sorted(counts[b["block_id"]] for b in d.body if b["type"] == "paragraph")
    gini = ratio(
        sum((2 * i - len(values) - 1) * v for i, v in enumerate(values, 1)), len(values) * sum(values)
    )
    pairs = {
        frozenset((e["src"], e["dst"]))
        for e in d.ir["layer4_graph"]["edges"]
        if e["type"] == "SHARES_CITATION" and e["src"] in d.sentences and e["dst"] in d.sentences
    }
    return dict(
        cites_per_1k=d.base["cites_per_1k"],
        first_para_cite_share=d.base["first_para_cite_share"],
        last_para_cite_share=d.base["last_para_cite_share"],
        integral_cite_share=ratio(integral, counts.total()),
        cite_para_gini=gini,
        shared_citation_density=ratio(len(pairs), comb(len(d.sentences), 2)),
    )


def historical(d):
    candidates = {e["sid"] for k in ("comparison_cue", "comparator") for e in d.events[k]}
    prompts = Counter(e["sid"] for e in d.events["comparator"] if e["prompt"])
    return dict(
        comparison_sentence_share=(
            d.base["comparison_sentence_share"],
            {sid: sid in candidates for sid in d.sentences},
        ),
        comparator_prompt_rate=(
            ratio(d.base["prompts"], len(d.sentences)),
            {sid: prompts[sid] for sid in d.sentences},
        ),
    )


# Direction describes the prespecified document interpretation. Span scores always rank
# the marked phenomenon (or local risk) highest and are never fitted to the anchors.
FAMILIES = {
    "structure": (
        structure,
        dict(
            words=0,
            sentences=0,
            paragraphs=0,
            avg_para_words=0,
            para_length_cv=0,
            has_contribution_list=0,
            list_items=0,
            contribution_pos=0,
            figures=0,
            tables=0,
            first_figure_pos=0,
            inline_math_per_1k=0,
            display_math_per_1k=0,
        ),
    ),
    "discourse": (
        discourse,
        dict(
            first_gap_pos=0,
            gap_sentence_share=0,
            first_author_stance_pos=0,
            gap_before_proposal=1,
            author_stance_share=0,
        ),
    ),
    "claims": (
        claims,
        dict(
            quantities_per_1k=0,
            quantity_support_share=1,
            booster_density=-1,
            hedge_density=0,
            unsupported_strong_claim_share=-1,
            claim_condition_share=1,
        ),
    ),
    "terminology": (
        terminology,
        dict(
            undefined_acronym_rate=-1,
            unexplained_method_term_rate=-1,
            adj_sent_overlap_mean=1,
            adj_sent_overlap_min=1,
            adj_para_entity_continuity=1,
            ending_term_coverage=1,
        ),
    ),
    "syntax": (
        syntax,
        dict(
            mean_dep_distance=-1,
            mean_tree_depth=-1,
            long_sentence_share=-1,
            mean_np_length=-1,
            root_subject_distance=-1,
            passive_voice_share=0,
        ),
    ),
    "citations": (
        citations,
        dict(
            cites_per_1k=0,
            first_para_cite_share=0,
            last_para_cite_share=0,
            integral_cite_share=0,
            cite_para_gini=0,
            shared_citation_density=0,
        ),
    ),
    "historical": (historical, dict(comparison_sentence_share=0, comparator_prompt_rate=-1)),
}


def _result(d, family, name, value):
    spans = []
    if isinstance(value, tuple):
        value, scores = value
        for sid, score in scores.items():
            s = d.sentences[sid]
            spans.append(
                dict(block_id=s["block_id"], sid=sid, char_span=s["char_span"], score=float(score))
            )
    return FactorResult(
        None if value is None else float(value), spans, family, FAMILIES[family][1][name]
    )


def _single(family, name, ir, content) -> FactorResult:
    d = _Intro(ir, content)
    return _result(d, family, name, FAMILIES[family][0](d)[name])


REGISTRY = {
    name: partial(_single, family, name)
    for family, (_, directions) in FAMILIES.items()
    for name in directions
}


def evaluate(ir, content):
    """All registered factors, sharing the Stage 2 baseline and one pass per family."""
    d = _Intro(ir, content)
    results = {}
    for family, (calculate, directions) in FAMILIES.items():
        values = calculate(d)
        for name in directions:
            results[name] = _result(d, family, name, values[name])
    return results
