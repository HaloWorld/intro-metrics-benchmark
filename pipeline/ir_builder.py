"""Build 4-layer Multimodal Intro IR (Tree + Graph) from a Document Bundle.

Uses Grammatical Proxy Substitution + Node Re-binding so an off-the-shelf English
dependency parser (spaCy en_core_web_trf) parses academic sentences containing
citations, math equations, and figure/table cross-references without breaking.
"""

from __future__ import annotations

from importlib.metadata import version
from itertools import combinations
import json
import re
from pathlib import Path
from typing import Any

from .models import sha256_bytes, sha256_json, validate_against_schema

PROXY_STRATEGY_VERSION = "grammatical-proxy-v2"

# Atomic forms used by the pinned English tokenizer.
PROXY_TOKENS = {
    ("citation", "integral_author"): "Smith",
    ("citation", "integral_numeric"): "RefPaper",
    ("equation", "term"): "MathTerm",
    ("equation", "clause"): "MathClause",
    ("equation", "standalone"): "MathBlock",
    ("crossref", "figure"): "FigureRef",
    ("crossref", "table"): "TableRef",
    ("crossref", "section"): "SectionRef",
    ("crossref", "theorem"): "TheoremRef",
    ("crossref", "equation"): "EquationRef",
    ("crossref", "algorithm"): "AlgorithmRef",
    ("url", "url"): "WebLink",
}

QUANT_RE = re.compile(
    r"(?:(?:[∼~≈><≤≥±+-]\s*)?\b\d+(?:\.\d+)?(?:\s*%|\s*[×xX]\b|\s*(?:ms|s|GB|MB|KB|TB|GHz|MHz|W|mW|fps|TOPS)\b|\+))|"
    r"(?:\b\d+(?:\.\d+)?\s*(?:percent|percentage\s+points?|times|fold|orders?\s+of\s+magnitude)\b)",
    re.IGNORECASE,
)

ACRONYM_DEF_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9-]+(?:\s+(?:[A-Za-z0-9-]+)){1,7})\s*\(([A-Z][A-Za-z0-9+/\-]{1,12}s?)\)"
)

METHOD_TERM_RE = re.compile(
    r"\b(?:"
    r"[A-Z]{2,}[a-z0-9]*[A-Z][A-Za-z0-9+\-]*"  # CamelCase/Mixed acronyms like OMPDart, SceneFormer, FastSynth, gpKVS
    r"|[A-Z][a-z]+[A-Z][A-Za-z0-9+\-]*"  # Multi-cap names like RocksDB, MobileNet, ResNet
    r"|[A-Z]{2,}[0-9]+[A-Za-z0-9+\-]*"  # TD3, L1, GPU, CXL, ResNet50
    r"|[A-Z]{3,}(?:\+[A-Z0-9]+)*"  # ATISS, STBP, SBRP, TD3+BC, ISTA, LASSO
    r"|[a-z]+-[A-Z][A-Za-z0-9]+"  # poly-SoS, k-NN
    r")\b"
)

METHOD_STOP = {
    "CPU",
    "GPU",
    "GPUs",
    "NVM",
    "USA",
    "ACM",
    "IEEE",
    "PDF",
    "API",
    "URL",
    "HTML",
    "XML",
    "JSON",
    "TXT",
    "SQL",
    "HTTP",
    "HTTPS",
    "UTF",
    "ASCII",
    "TABLE",
    "FIGURE",
    "SECTION",
    "INTRODUCTION",
    "BACKGROUND",
    "METHOD",
    "RESULTS",
    "CONCLUSION",
    "RELATED",
    "WORK",
    "I",
    "II",
    "III",
    "IV",
    "VI",
    "VII",
    "VIII",
    "IX",
    "THE",
    "AND",
    "FOR",
    "WITH",
}

DISCOURSE_CUES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"^(?:However|Nevertheless|Nonetheless|Yet|Still|Conversely|In\s+contrast|On\s+the\s+other\s+hand|Unfortunately|By\s+contrast)\b",
            re.I,
        ),
        "contrast",
    ),
    (
        re.compile(
            r"^(?:Although|Though|While|Whereas|Despite|In\s+spite\s+of|Even\s+though|Be\s+that\s+as\s+it\s+may)\b",
            re.I,
        ),
        "concession",
    ),
    (
        re.compile(
            r"^(?:Therefore|Thus|Hence|Consequently|As\s+a\s+result|Accordingly|Driven\s+by\s+these|To\s+address\s+these|To\s+overcome|To\s+tackle)\b",
            re.I,
        ),
        "causal_or_solution",
    ),
    (
        re.compile(
            r"^(?:Specifically|In\s+particular|For\s+example|For\s+instance|More\s+specifically|Namely|Concretely)\b",
            re.I,
        ),
        "elaboration",
    ),
    (
        re.compile(
            r"^(?:In\s+summary|In\s+short|Overall|Finally|To\s+summarize|In\s+this\s+(?:work|paper))\b",
            re.I,
        ),
        "summary_or_claim",
    ),
    (
        re.compile(
            r"^(?:Furthermore|Moreover|Additionally|In\s+addition|Also|Next|Second|Third)\b",
            re.I,
        ),
        "additive",
    ),
]


def _pick_proxy(
    seg: dict[str, Any], crossref_map: dict[str, dict[str, Any]]
) -> str | None:
    kind = seg["kind"]
    role = seg["role"]
    if kind == "citation":
        if role == "paren":
            return None  # Detached before parsing, re-attached via CITE_MOD edge
        surface = seg["surface"].strip()
        if surface.startswith("["):
            return PROXY_TOKENS[("citation", "integral_numeric")]
        return PROXY_TOKENS[("citation", "integral_author")]
    if kind == "footnote_ref":
        return None  # Detached before parsing
    if kind == "equation":
        return PROXY_TOKENS.get(("equation", role), "MathTerm")
    if kind == "crossref":
        ref_info = crossref_map.get(seg["ref"], {})
        rtype = ref_info.get("ref_type", "section")
        return PROXY_TOKENS.get(("crossref", rtype), "SectionRef")
    if kind == "url":
        return PROXY_TOKENS[("url", "url")]
    return "SpecialNode"


def prepare_block_for_parser(
    block: dict[str, Any],
    crossref_map: dict[str, dict[str, Any]],
):
    """Convert block segments into parser-ready proxy text + proxy node map + detached paren nodes."""
    chars, mapping, proxies, detached = [], [], [], []
    original = 0
    for segment in block["segments"]:
        surface = segment.get("v", segment.get("surface", ""))
        end = original + len(surface)
        if segment["t"] == "text":
            for i, char in enumerate(surface, original):
                if char.isspace() and chars and chars[-1].isspace():
                    continue
                chars.append(char)
                mapping.append((i, i + 1))
        else:
            proxy = _pick_proxy(segment, crossref_map)
            record = dict(
                ref=segment["ref"],
                kind=segment["kind"],
                role=segment["role"],
                surface=surface,
                start=original,
                end=end,
            )
            if proxy is None:
                anchor = next(
                    (
                        i
                        for i in range(len(chars) - 1, -1, -1)
                        if not chars[i].isspace()
                    ),
                    0,
                )
                detached.append(dict(**record, anchor_char=anchor))
            else:
                if chars and not chars[-1].isspace():
                    chars.append(" ")
                    mapping.append((original, original))
                start = len(chars)
                chars.extend(proxy)
                mapping.extend([(original, end)] * len(proxy))
                proxies.append(
                    dict(
                        **record,
                        proxy_start=start,
                        proxy_end=len(chars),
                        proxy_word=proxy,
                    )
                )
                chars.append(" ")
                mapping.append((end, end))
        original = end
    return "".join(chars), proxies, detached, mapping


def _subtree_bounds(token: Any) -> tuple[int, int]:
    idxs = [t.i for t in token.subtree]
    return min(idxs), max(idxs)


def _extract_full_np_chunks(
    sent: Any, token_records: list[dict[str, Any]], sent_start_i: int
) -> list[dict[str, Any]]:
    """Build full academic NP chunks including 'of/in/over' prepositional complements."""
    chunks: list[dict[str, Any]] = []
    seen_heads: set[int] = set()
    for nc in sent.noun_chunks:
        head = nc.root
        if head.i in seen_heads:
            continue
        seen_heads.add(head.i)
        # Base noun chunk token indices (relative to sentence)
        base_start = nc.start - sent_start_i
        base_end = nc.end - sent_start_i - 1

        # Extend rightward over tightly bound `prep -> pobj` (e.g., "work of Mucha et al. [28]", "results of the preliminary version [2]")
        ext_end = base_end
        relcl_spans: list[dict[str, Any]] = []
        modifiers = []
        for child in head.children:
            if (
                child.i > head.i
                and child.dep_ == "prep"
                and child.lemma_.lower()
                in (
                    "of",
                    "in",
                    "by",
                    "from",
                    "on",
                    "for",
                )
            ):
                ext_end = max(ext_end, _subtree_bounds(child)[1] - sent_start_i)
                modifiers.extend(child.children)
            elif child.dep_ in ("relcl", "acl:relcl", "acl"):
                modifiers.append(child)
        while modifiers:
            modifier = modifiers.pop()
            if modifier.dep_ not in ("relcl", "acl:relcl", "acl"):
                modifiers.extend(modifier.children)
                continue
            first, last = _subtree_bounds(modifier)
            start, end = first - sent_start_i, last - sent_start_i
            if start > base_end:
                ext_end = min(ext_end, start - 1)
            relcl_spans.append(
                {
                    "dep": modifier.dep_,
                    "head_token": modifier.i - sent_start_i,
                    "token_span": [start, end],
                    "text": " ".join(t["text"] for t in token_records[start : end + 1]),
                }
            )
        relcl_spans.sort(key=lambda clause: clause["token_span"])
        while ext_end > base_end and token_records[ext_end]["pos"] == "PUNCT":
            ext_end -= 1

        # Collect any citations/crossrefs/entities inside the extended NP span
        sub_tokens = token_records[base_start : ext_end + 1]
        cites = []
        for tok in sub_tokens:
            if tok["kind"] == "citation":
                cites.append(tok["node_ref"])
            cites.extend(tok.get("attached_citations", []))
        has_propn = any(
            tok["pos"] == "PROPN" or tok["kind"] in ("citation", "crossref")
            for tok in sub_tokens
        )

        chunks.append(
            {
                "head_token": head.i - sent_start_i,
                "head_lemma": head.lemma_,
                "base_token_span": [base_start, base_end],
                "extended_token_span": [base_start, ext_end],
                "base_text": " ".join(
                    token_records[j]["text"] for j in range(base_start, base_end + 1)
                ),
                "extended_text": " ".join(
                    token_records[j]["text"] for j in range(base_start, ext_end + 1)
                ),
                "citations": sorted(set(cites)),
                "has_proper_or_cite": has_propn or bool(cites),
                "attached_clauses": relcl_spans,
            }
        )
    return chunks


def _extract_clauses(
    sent: Any, token_records: list[dict[str, Any]], sent_start_i: int
) -> list[dict[str, Any]]:
    clauses: list[dict[str, Any]] = []
    for tok in sent:
        if tok.dep_ in (
            "ROOT",
            "relcl",
            "acl:relcl",
            "acl",
            "advcl",
            "ccomp",
            "xcomp",
            "conj",
        ) and tok.pos_ in ("VERB", "AUX", "ADJ"):
            s_min, s_max = _subtree_bounds(tok)
            rs, re_ = s_min - sent_start_i, s_max - sent_start_i
            subj = [
                c for c in tok.children if c.dep_ in ("nsubj", "nsubjpass", "csubj")
            ]
            subj_text = None
            if subj:
                smn, smx = _subtree_bounds(subj[0])
                subj_text = " ".join(
                    token_records[j]["text"]
                    for j in range(smn - sent_start_i, smx - sent_start_i + 1)
                )
            clauses.append(
                {
                    "clause_type": "main" if tok.dep_ == "ROOT" else tok.dep_,
                    "predicate_token": tok.i - sent_start_i,
                    "predicate_lemma": tok.lemma_,
                    "parent_head_token": None
                    if tok.dep_ == "ROOT"
                    else tok.head.i - sent_start_i,
                    "subject_text": subj_text,
                    "token_span": [rs, re_],
                    "text": " ".join(
                        token_records[j]["text"] for j in range(rs, re_ + 1)
                    ),
                }
            )
    return clauses


def build_intro_ir(bundle_dir: Path, nlp: Any, spacy_model_name: str) -> dict[str, Any]:
    content = json.loads((bundle_dir / "content.json").read_text(encoding="utf-8"))
    nodes = {
        k: json.loads((bundle_dir / "nodes" / f"{k}.json").read_text(encoding="utf-8"))
        for k in ("citations", "equations", "crossrefs", "footnotes")
    }
    tables = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((bundle_dir / "tables").glob("*.json"))
    ]
    figures = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((bundle_dir / "figures").glob("*.json"))
    ]

    cite_map = {c["id"]: c for c in nodes["citations"]}
    crossref_map = {r["id"]: r for r in nodes["crossrefs"]}

    l1_blocks: list[dict[str, Any]] = []
    l1_sentences: list[dict[str, Any]] = []
    l3_syntax: list[dict[str, Any]] = []
    l4_edges: list[dict[str, Any]] = []

    quant_values: list[dict[str, Any]] = []
    acronym_defs: list[dict[str, Any]] = []
    method_terms: dict[str, dict[str, Any]] = {}

    sent_counter = 0
    cite_key_to_sents: dict[str, list[str]] = {}
    acronym_to_def_sent: dict[str, str] = {}
    list_groups: dict[str, list[str]] = {}
    prev_sid_in_doc: str | None = None

    for block in content["blocks"]:
        bid = block["block_id"]
        btype = block["type"]
        if btype == "list_item" and block.get("list_group_id"):
            list_groups.setdefault(block["list_group_id"], []).append(bid)

        proxy_text, proxy_nodes, detached_nodes, offsets = prepare_block_for_parser(
            block, crossref_map
        )
        plain_text = "".join(
            s.get("v", s.get("surface", "")) for s in block["segments"]
        )
        l1_blocks.append(
            {
                "block_id": bid,
                "type": btype,
                "level": block.get("level"),
                "list_group_id": block.get("list_group_id"),
                "text": plain_text,
                "source_spans": block.get("source_spans", []),
            }
        )

        if btype == "display_equation" or not proxy_text:
            continue

        doc = nlp(proxy_text)
        for sent in doc.sents:
            sent_text_proxy = sent.text.strip()
            if not sent_text_proxy:
                continue
            sent_counter += 1
            sid = f"s{sent_counter:03d}"
            sent_start_i = sent.start
            sent_char_start = sent.start_char
            sent_char_end = sent.end_char

            # Map detached paren citations / footnotes falling within this sentence's proxy char range
            sent_detached = [
                dn
                for dn in detached_nodes
                if sent_char_start <= dn["anchor_char"] < sent_char_end
            ]

            token_records: list[dict[str, Any]] = []
            sent_cite_refs: list[str] = []

            for tok in sent:
                rel_i = tok.i - sent_start_i
                t_start = tok.idx
                t_end = tok.idx + len(tok.text)

                matched_proxy = next(
                    (
                        pn
                        for pn in proxy_nodes
                        if not (
                            t_end <= pn["proxy_start"] or t_start >= pn["proxy_end"]
                        )
                    ),
                    None,
                )
                if matched_proxy:
                    kind = matched_proxy["kind"]
                    node_ref = matched_proxy["ref"]
                    display_text = matched_proxy["surface"]
                    pos = "PROPN" if kind in ("citation", "crossref") else tok.pos_
                    if kind == "citation":
                        sent_cite_refs.append(node_ref)
                    elif kind == "crossref":
                        cref = crossref_map.get(node_ref, {})
                        if cref.get("target_id") in {a["id"] for a in tables + figures}:
                            l4_edges.append(
                                {
                                    "type": "REFERS_TO_ASSET",
                                    "src": f"{sid}:t{rel_i}",
                                    "dst": cref["target_id"],
                                    "meta": {
                                        "surface": display_text,
                                        "ref_id": node_ref,
                                    },
                                }
                            )
                else:
                    kind = "word"
                    node_ref = None
                    display_text = tok.text
                    pos = tok.pos_

                token_records.append(
                    {
                        "i": rel_i,
                        "kind": kind,
                        "node_ref": node_ref,
                        "text": display_text,
                        "lemma": tok.lemma_ if kind == "word" else display_text,
                        "pos": pos,
                        "tag": tok.tag_,
                        "dep": tok.dep_,
                        "head": -1 if tok.dep_ == "ROOT" else tok.head.i - sent_start_i,
                        "children": [c.i - sent_start_i for c in tok.children],
                        "char_start": offsets[t_start][0],
                        "char_end": offsets[t_end - 1][1],
                        "attached_citations": [],
                        "attached_footnotes": [],
                        "_proxy_start": t_start,
                        "_proxy_end": t_end,
                    }
                )

            # Re-attach detached paren citations onto the nearest preceding content token
            for dn in sent_detached:
                candidates = [
                    t
                    for t in token_records
                    if t["_proxy_start"] <= dn["anchor_char"]
                    and t["pos"] not in ("PUNCT", "SPACE")
                ]
                target = candidates[-1] if candidates else token_records[0]
                is_cite = dn["kind"] == "citation"
                target[
                    "attached_citations" if is_cite else "attached_footnotes"
                ].append(dn["ref"])
                if is_cite:
                    sent_cite_refs.append(dn["ref"])
                    l4_edges.append(
                        dict(
                            type="CITE_MOD",
                            src=f"{sid}:t{target['i']}",
                            dst=dn["ref"],
                            meta={
                                "surface": dn["surface"],
                                "basis": "nearest preceding content token",
                            },
                        )
                    )

            # Source spans index actual block characters, including detached nodes.
            low = min(
                [offsets[sent_char_start][0]] + [n["start"] for n in sent_detached]
            )
            high = max(
                [offsets[sent_char_end - 1][1]] + [n["end"] for n in sent_detached]
            )
            while low < high and plain_text[low].isspace():
                low += 1
            while high > low and plain_text[high - 1].isspace():
                high -= 1
            sent_restored = plain_text[low:high]
            # Compute NP chunks & clauses BEFORE stripping internal helper keys
            noun_chunks = _extract_full_np_chunks(sent, token_records, sent_start_i)
            clauses = _extract_clauses(sent, token_records, sent_start_i)
            for tr in token_records:
                tr.pop("_proxy_start", None)
                tr.pop("_proxy_end", None)

            l1_sentences.append(
                {
                    "sid": sid,
                    "block_id": bid,
                    "text": sent_restored,
                    "char_span": [low, high],
                    "token_count": len(token_records),
                    "source_spans": block.get("source_spans", []),
                }
            )
            l3_syntax.append(
                {
                    "sid": sid,
                    "block_id": bid,
                    "text": sent_restored,
                    "tokens": token_records,
                    "noun_chunks": noun_chunks,
                    "clauses": clauses,
                }
            )

            # Layer 2 surface academic entities on restored sentence
            for m in QUANT_RE.finditer(sent_restored):
                quant_values.append(
                    {
                        "sid": sid,
                        "block_id": bid,
                        "text": m.group(0),
                        "char_start": low + m.start(),
                        "char_end": low + m.end(),
                    }
                )
            for m in ACRONYM_DEF_RE.finditer(sent_restored):
                long_f, short_f = m.group(1).strip(), m.group(2).strip()
                if len(short_f) >= 2 and not re.fullmatch(
                    r"(?:19|20)\d{2}[a-z]?", short_f
                ):
                    acronym_defs.append(
                        {
                            "sid": sid,
                            "block_id": bid,
                            "short": short_f,
                            "long": long_f,
                        }
                    )
                    acronym_to_def_sent.setdefault(short_f, sid)
            for m in METHOD_TERM_RE.finditer(sent_restored):
                term = m.group(0)
                if term in METHOD_STOP:
                    continue
                entry = method_terms.setdefault(
                    term, {"term": term, "sids": [], "count": 0}
                )
                entry["count"] += 1
                if sid not in entry["sids"]:
                    entry["sids"].append(sid)

            # Layer 4: DEFINES_ACRONYM edges for subsequent acronym mentions
            for abbr, def_sid in acronym_to_def_sent.items():
                if def_sid != sid and re.search(
                    rf"\b{re.escape(abbr)}\b", sent_restored
                ):
                    l4_edges.append(
                        {
                            "type": "DEFINES_ACRONYM",
                            "src": def_sid,
                            "dst": sid,
                            "meta": {"acronym": abbr},
                        }
                    )

            # Layer 4: SHARES_CITATION tracking
            for cid in sorted(set(sent_cite_refs)):
                cobj = cite_map.get(cid, {})
                for item in cobj.get("items", []):
                    key = item.get("key") or item.get("raw_label")
                    if key:
                        cite_key_to_sents.setdefault(key, []).append(sid)

            # Layer 4: DISCOURSE_CUE edges
            if prev_sid_in_doc and btype != "heading":
                for pat, rel_kind in DISCOURSE_CUES:
                    cm = pat.match(sent_restored)
                    if cm:
                        l4_edges.append(
                            {
                                "type": "DISCOURSE_CUE",
                                "src": prev_sid_in_doc,
                                "dst": sid,
                                "meta": {"cue": cm.group(0), "relation": rel_kind},
                            }
                        )
                        break

            prev_sid_in_doc = sid

    # Finalize Layer 4: SHARES_CITATION & LIST_PARALLEL edges
    for key, sids in sorted(cite_key_to_sents.items()):
        for src, dst in combinations(sorted(set(sids)), 2):
            l4_edges.append(
                {
                    "type": "SHARES_CITATION",
                    "src": src,
                    "dst": dst,
                    "meta": {"citation_key": key},
                }
            )

    for lg_id, bids in list_groups.items():
        for i in range(len(bids) - 1):
            l4_edges.append(
                {
                    "type": "LIST_PARALLEL",
                    "src": bids[i],
                    "dst": bids[i + 1],
                    "meta": {"list_group_id": lg_id},
                }
            )

    ir = {
        "schema_version": "intro-ir-v1",
        "doc_id": content["doc_id"],
        "parser_meta": {
            "spacy_model": spacy_model_name,
            "model_version": nlp.meta.get("version"),
            "spacy_version": version("spacy"),
            "proxy_strategy_version": PROXY_STRATEGY_VERSION,
            "content_sha256": sha256_json(content),
            "bundle_sha256": sha256_json(
                json.loads((bundle_dir / "manifest.json").read_text())["file_sha256"]
            ),
        },
        "layer1_structure": {
            "blocks": l1_blocks,
            "sentences": l1_sentences,
            "assets": {
                "tables": [
                    {
                        "id": t["id"],
                        "caption": t.get("caption"),
                        "headers": t.get("headers"),
                        "row_count": len(t.get("rows", [])),
                    }
                    for t in tables
                ],
                "figures": [
                    {
                        "id": f["id"],
                        "caption": f.get("caption"),
                        "png_relpath": f.get("png_relpath"),
                    }
                    for f in figures
                ],
                "footnotes": nodes["footnotes"],
            },
        },
        "layer2_entities": {
            "citations": nodes["citations"],
            "equations": nodes["equations"],
            "crossrefs": nodes["crossrefs"],
            "quant_values": quant_values,
            "acronym_defs": acronym_defs,
            "method_terms": sorted(
                method_terms.values(), key=lambda x: (-x["count"], x["term"])
            ),
        },
        "layer3_syntax": l3_syntax,
        "layer4_graph": {
            "edges": l4_edges,
        },
    }

    errors = validate_against_schema(ir, "ir.schema.json")
    if errors:
        raise ValueError(
            f"IR schema validation failed for {content['doc_id']}: {errors[:3]}"
        )
    serialized = (json.dumps(ir, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    (bundle_dir / "ir.json").write_bytes(serialized)
    path = bundle_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["ir_sha256"] = sha256_bytes(serialized)
    path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return ir
