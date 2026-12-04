"""Descriptive Stage 2 factors for a corpus's primary extractions."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re

from . import corpus, sources
from .comparator_experiment import analyze_comparative_claims, COMP_NOUNS, COMP_VERBS


def proportion(n, d):
    return n / d if d else None


def comparison_tokens(tokens):
    """A broader, fixed sampling frame, independent of the rule's resolution."""
    for t in tokens:
        lemma = t["lemma"].lower()
        if (
            t["pos"] == "VERB"
            and lemma in COMP_VERBS | {"compare"}
            or t["pos"] == "NOUN"
            and lemma in COMP_NOUNS
            or t["tag"] in {"JJR", "RBR"}
        ):
            yield t


def extract(ir, content):
    """Return measurements and their block-local evidence without reading files."""
    doc = ir["doc_id"]
    structure = ir["layer1_structure"]
    entities = ir["layer2_entities"]
    blocks = {b["block_id"]: b for b in structure["blocks"]}
    body = [b for b in blocks.values() if b["type"] in ("paragraph", "list_item")]
    body_ids = {b["block_id"] for b in body}
    sentences = {
        s["sid"]: s for s in structure["sentences"] if s["block_id"] in body_ids
    }
    in_block = defaultdict(list)
    for s in sentences.values():
        in_block[s["block_id"]].append(s)
    evidence = []

    def add(kind, bid, sid, span, **details):
        evidence.append(
            dict(
                kind=kind,
                scope="sentence" if sid else "block",
                doc_id=doc,
                block_id=bid,
                sid=sid,
                char_span=list(span),
                **details,
            )
        )

    for s in sentences.values():
        add("sentence", s["block_id"], s["sid"], s["char_span"], text=s["text"])

    count = Counter()
    groups = set()
    prev = ""
    for b in blocks.values():
        bid, text = b["block_id"], b["text"]
        if b["type"] == "list_item":
            group = b["list_group_id"] or bid
            if re.search(
                r"\b(?:our|main|following|key)\s+contributions?\b|\bcontributions?\s+(?:are|include)",
                prev + " " + text[:80],
                re.I,
            ):
                groups.add(group)
            count["list_items"] += 1
        prev = text[-240:]

    nodes = {
        k: {n["id"]: n for n in entities[k]}
        for k in ("citations", "equations", "crossrefs")
    }
    assets = {
        k: {a["id"] for a in structure["assets"][k]} for k in ("figures", "tables")
    }
    cited_blocks = Counter()
    supports = defaultdict(list)
    for b in content["blocks"]:
        bid = b["block_id"]
        pos = 0
        for seg in b["segments"]:
            surface = seg.get("v", seg.get("surface", ""))
            start, pos = pos, pos + len(surface)
            kind = seg.get("kind")
            if (
                kind not in ("citation", "equation", "crossref")
                or b["type"] == "heading"
            ):
                continue
            ref = seg["ref"]
            sentence = next(
                (
                    s
                    for s in in_block[bid]
                    if s["char_span"][0] < pos and start < s["char_span"][1]
                ),
                None,
            )
            sid = sentence["sid"] if sentence else None
            if kind == "crossref":
                node = nodes["crossrefs"][ref]
                if node["ref_type"] not in ("figure", "table"):
                    continue
                target = node.get("target_id") or node.get("number")
                if target:
                    assets[node["ref_type"] + "s"].add(target)
                kind = "asset_ref"
            elif kind == "equation":
                kind = nodes["equations"][ref]["mode"] + "_equation"
            elif bid in body_ids:
                cited_blocks[bid] += 1
            add(kind, bid, sid, (start, pos), ref=ref)
            count[kind] += 1
            if kind in ("citation", "asset_ref"):
                supports[bid].append((sid, ref))

    supported = 0
    for q in entities["quant_values"]:
        bid, sid = q["block_id"], q["sid"]
        if sid not in sentences:
            continue
        support = supports[bid]
        add(
            "quantity",
            bid,
            sid,
            (q["char_start"], q["char_end"]),
            same_sentence=[ref for owner, ref in support if owner == sid],
            same_block=[ref for _, ref in support],
        )
        count["quantity"] += 1
        supported += bool(support)

    marker_sids = set()
    for edge in ir["layer4_graph"]["edges"]:
        if edge["type"] != "DISCOURSE_CUE" or edge["dst"] not in sentences:
            continue
        meta = edge["meta"]
        if meta["relation"] not in ("contrast", "concession") and not meta[
            "cue"
        ].lower().startswith(("to address", "to overcome", "to tackle")):
            continue
        s = sentences[edge["dst"]]
        start = s["char_span"][0]
        add("gap_marker", s["block_id"], s["sid"], (start, start + len(meta["cue"])))
        marker_sids.add(s["sid"])

    candidate_sids = set()
    for s in ir["layer3_syntax"]:
        if s["sid"] in sentences:
            for t in comparison_tokens(s["tokens"]):
                add(
                    "comparison_cue",
                    s["block_id"],
                    s["sid"],
                    (t["char_start"], t["char_end"]),
                )
                candidate_sids.add(s["sid"])
    prompts = 0
    for f in analyze_comparative_claims(ir):
        if f["sid"] in sentences:
            start = f["predicate_offset"]
            add(
                "comparator",
                f["block_id"],
                f["sid"],
                (start, start + len(f["predicate"])),
                prompt=f["should_prompt"],
                resolution=f["resolution"],
            )
            candidate_sids.add(f["sid"])
            prompts += f["should_prompt"]

    words = sum(len(b["text"].split()) for b in body)
    n = len(sentences)
    paras = [b["block_id"] for b in body if b["type"] == "paragraph"]
    for b in body:
        if b["type"] == "list_item":
            bid = b["block_id"]
            for s in in_block[bid]:
                add(
                    "list_item",
                    bid,
                    s["sid"],
                    s["char_span"],
                    contribution=(b["list_group_id"] or bid) in groups,
                )
    total_cites = sum(cited_blocks.values())
    first = next((i for i, sid in enumerate(sentences) if sid in marker_sids), None)
    values = dict(
        words=words,
        paragraphs=len(paras),
        sentences=n,
        contribution_list=bool(groups),
        list_items=count["list_items"],
        figures=len(assets["figures"]),
        tables=len(assets["tables"]),
        inline_math_per_1k=proportion(1000 * count["inline_equation"], words),
        display_math_per_1k=proportion(1000 * count["display_equation"], words),
        cites_per_1k=proportion(1000 * total_cites, words),
        first_para_cite_share=proportion(cited_blocks[paras[0]], total_cites)
        if paras
        else None,
        last_para_cite_share=proportion(cited_blocks[paras[-1]], total_cites)
        if paras
        else None,
        quantities=count["quantity"],
        quantity_support_share=proportion(supported, count["quantity"]),
        first_gap_position=first / max(1, n - 1) if first is not None else None,
        gap_sentence_share=proportion(len(marker_sids), n),
        comparison_sentence_share=proportion(len(candidate_sids), n),
        prompts=prompts,
    )
    return dict(
        doc_id=doc,
        content_sha256=ir["parser_meta"]["content_sha256"],
        factors=values,
        evidence=evidence,
    )


def primary_bundles(root):
    works = {w["work_id"]: w for w in sources.rows(root / "works.jsonl")}
    catalog = sources.read(sources.DATA / "benchmark/sampling/venues.json")
    venues = {v["series"]: v for v in catalog["venues"]}
    for d in sources.rows(root / "documents.jsonl"):
        e = next(
            e
            for e in d["extractions"]
            if e["extraction_id"] == d["primary_extraction_id"]
        )
        directory = root / e["bundle_dir"]
        w = works[d["work_id"]]
        rank, area = w.get("rank"), w.get("area")
        if venue := venues.get(w.get("venue_series")):
            rank = rank or ("outside" if venue["rank"] == "O" else venue["rank"])
            area = area or catalog["areas"][venue["area"]]
        yield directory, d, dict(
            split=d["split"],
            route=e["route"],
            qa=e["qa_status"],
            year=w.get("year"),
            rank=rank,
            area=area,
            venue_series=w.get("venue_series"),
        )


def corpus_rows(root):
    for directory, _, metadata in primary_bundles(root):
        row = extract(sources.read(directory / "ir.json"), sources.read(directory / "content.json"))
        yield {**row, **metadata}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("corpora", type=Path, nargs="+")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    corpus.jsonl(args.output, (r for root in args.corpora for r in corpus_rows(root)))
