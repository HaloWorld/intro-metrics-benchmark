"""Route C: Markdown (+ inline LaTeX math) ingestion adapter (e.g. Re2 / editor drafts)."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .models import (
    classify_citation_role,
    classify_equation_role,
    clean_ws,
    extract_math_symbols,
    run_bundle_qa,
    sha256_bytes,
    write_bundle,
)

# Common inline citation patterns in academic Markdown / PDF prose:
# 1. Numeric brackets: [1], [4, 17, 29], [1-3]
# 2. Author-year parenthetical: (Han et al., 2015; 2016; Wen et al., 2016)
# 3. Author-year integral: Natarajan (1995), Hoefler et al. (2021)
NUMERIC_CITE_RE = re.compile(r"\[\s*\d+(?:\s*[,;–—-]\s*\d+)*\s*\]")
PAREN_AUTHOR_YEAR_RE = re.compile(
    r"\((?:[^()]{0,120}\b(?:19|20)\d{2}[a-z]?(?:\s*;\s*[^()]{0,80}\b(?:19|20)\d{2}[a-z]?)*)\)"
)
INTEGRAL_AUTHOR_YEAR_RE = re.compile(
    r"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+|\s+et\s+al\.)?)\s*\(((?:19|20)\d{2}[a-z]?)\)"
)
CROSSREF_RE = re.compile(
    r"\b(Figures?|Figs?\.|Tables?|Tabs?\.|Sections?|Secs?\.|Sects?\.|Theorems?|Thms?\.|Equations?|Eqs?\.|Algorithms?|Algs?\.)\s*"
    r"(\(?(?:\d+(?:\.\d+)*|[IVX]{1,4}|[A-Z]\.\d+)\)?)\b"
)
INLINE_MATH_RE = re.compile(r"(?<!\\)\$(?!\$)(.+?)(?<!\\)\$")
FOOTNOTE_SUP_RE = re.compile(r"\$\{\}\^\{(\d+)\}\$")


def _ref_type(prefix: str) -> str:
    p = prefix.lower().rstrip(".")
    if p.startswith("fig"):
        return "figure"
    if p.startswith("tab"):
        return "table"
    if p.startswith("sec"):
        return "section"
    if p.startswith("th"):
        return "theorem"
    if p.startswith("eq"):
        return "equation"
    return "algorithm"


def tokenize_inline_nodes(
    text: str,
    nodes: dict[str, list[dict[str, Any]]],
    counters: dict[str, int],
    *,
    parse_latex_math: bool = True,
) -> list[dict[str, Any]]:
    """Scan a clean text block for math, footnotes, citations, and crossrefs into typed segments."""
    spans: list[tuple[int, int, str, dict[str, Any]]] = []

    def overlaps(s: int, e: int) -> bool:
        return any(not (e <= a or s >= b) for a, b, _, _ in spans)

    # Repair only a math expression split directly after a relation sign.
    if parse_latex_math:
        text = re.sub(r"([<>=])\s*\$\s+\$\s*", r"\1 ", text)
        for m in FOOTNOTE_SUP_RE.finditer(text):
            spans.append(
                (
                    m.start(),
                    m.end(),
                    "footnote_ref",
                    {"marker": m.group(1), "surface": m.group(0)},
                )
            )
        for m in INLINE_MATH_RE.finditer(text):
            if not overlaps(m.start(), m.end()):
                spans.append(
                    (
                        m.start(),
                        m.end(),
                        "equation",
                        {"latex": m.group(1).strip(), "surface": m.group(0)},
                    )
                )

    # 3. Cross-references (Table 1, Figure 1, Section 2, Theorem 4.3, Eq. (3))
    for m in CROSSREF_RE.finditer(text):
        if not overlaps(m.start(), m.end()):
            rtype = _ref_type(m.group(1))
            num = m.group(2).strip("()")
            target = (
                f"{'fig' if rtype == 'figure' else 'table'}_{num}"
                if rtype in ("figure", "table")
                else None
            )
            spans.append(
                (
                    m.start(),
                    m.end(),
                    "crossref",
                    {
                        "ref_type": rtype,
                        "number": num,
                        "target_id": target,
                        "surface": m.group(0),
                    },
                )
            )

    # 4. Citations: integral Author (Year), parenthetical (Author, Year), numeric [1, 2]
    for m in INTEGRAL_AUTHOR_YEAR_RE.finditer(text):
        if not overlaps(m.start(), m.end()):
            spans.append(
                (
                    m.start(),
                    m.end(),
                    "citation",
                    {
                        "surface": m.group(0),
                        "style_hint": "integral",
                        "items": [
                            {
                                "raw_label": m.group(0),
                                "authors": m.group(1),
                                "year": m.group(2),
                            }
                        ],
                    },
                )
            )
    for m in PAREN_AUTHOR_YEAR_RE.finditer(text):
        if not overlaps(m.start(), m.end()):
            inner = m.group(0)[1:-1]
            # Filter out non-citation parentheticals containing a year-like number without names/semicolons
            if not re.search(r"[A-Z][a-z]+", inner):
                continue
            items = [
                {"raw_label": part.strip()} for part in inner.split(";") if part.strip()
            ]
            spans.append(
                (
                    m.start(),
                    m.end(),
                    "citation",
                    {
                        "surface": m.group(0),
                        "style_hint": None,
                        "items": items,
                    },
                )
            )
    for m in NUMERIC_CITE_RE.finditer(text):
        if not overlaps(m.start(), m.end()):
            inner = m.group(0)[1:-1]
            items = [
                {"raw_label": x.strip()} for x in re.split(r"[,;]", inner) if x.strip()
            ]
            spans.append(
                (
                    m.start(),
                    m.end(),
                    "citation",
                    {
                        "surface": m.group(0),
                        "style_hint": None,
                        "items": items,
                    },
                )
            )

    spans.sort(key=lambda x: x[0])
    segments: list[dict[str, Any]] = []
    cursor = 0
    for s, e, kind, info in spans:
        if s > cursor:
            segments.append({"t": "text", "v": text[cursor:s]})
        prev_txt = text[:s]
        next_txt = text[e:]
        if kind == "citation":
            counters["citation"] += 1
            cid = f"c{counters['citation']}"
            role = info.get("style_hint") or classify_citation_role(
                prev_txt, next_txt, info["surface"]
            )
            nodes["citations"].append(
                {
                    "id": cid,
                    "style": role,
                    "surface": info["surface"],
                    "items": info["items"],
                }
            )
            segments.append(
                {
                    "t": "node",
                    "ref": cid,
                    "kind": "citation",
                    "role": role,
                    "surface": info["surface"],
                }
            )
        elif kind == "equation":
            counters["equation"] += 1
            eid = f"e{counters['equation']}"
            role = classify_equation_role(info["latex"], "inline")
            nodes["equations"].append(
                {
                    "id": eid,
                    "mode": "inline",
                    "syntactic_role": role,
                    "latex": info["latex"],
                    "symbols": extract_math_symbols(info["latex"]),
                }
            )
            segments.append(
                {
                    "t": "node",
                    "ref": eid,
                    "kind": "equation",
                    "role": role,
                    "surface": f"${info['latex']}$",
                }
            )
        elif kind == "crossref":
            counters["crossref"] += 1
            rid = f"r{counters['crossref']}"
            role = (
                "asset_ref"
                if info["ref_type"] in ("figure", "table")
                else "section_ref"
            )
            nodes["crossrefs"].append(
                {
                    "id": rid,
                    "ref_type": info["ref_type"],
                    "number": info["number"],
                    "surface": info["surface"],
                    "target_id": info["target_id"],
                }
            )
            segments.append(
                {
                    "t": "node",
                    "ref": rid,
                    "kind": "crossref",
                    "role": role,
                    "surface": info["surface"],
                }
            )
        elif kind == "footnote_ref":
            fid = f"fn{info['marker']}"
            segments.append(
                {
                    "t": "node",
                    "ref": fid,
                    "kind": "footnote_ref",
                    "role": "footnote",
                    "surface": info["surface"],
                }
            )
        cursor = e

    if cursor < len(text):
        segments.append({"t": "text", "v": text[cursor:]})
    return segments or [{"t": "text", "v": ""}]


def checked_intro_lines(lines):
    """Clip a registered numbered introduction at an earlier, explicit peer section."""
    if not lines:
        return lines, None
    start = re.match(r"^\s*(#{1,6})\s+(\d+)[.)]?\s+introduction\b", lines[0], re.I)
    if not start:
        return lines, None
    section = int(start[2])
    for i, line in enumerate(lines[1:], 1):
        peer = re.match(r"^\s*(#{1,6})\s+(\d+)[.)]?\s+\S", line)
        if not peer or len(peer[1]) > len(start[1]) or int(peer[2]) <= section:
            continue
        # Text export can glue the next all-caps heading to the preceding paragraph.
        # Require a later numbered peer as corroboration and a unique earlier marker.
        if int(peer[2]) > section + 1:
            folded = re.compile(
                rf"(?<=[.!?])\s+({section + 1}\s+[A-Z][A-Z -]{{1,65}})\s*$"
            )
            matches = [
                (j, m)
                for j, previous in enumerate(lines[:i])
                if (m := folded.search(previous))
            ]
            if len(matches) == 1:
                j, marker = matches[0]
                return [*lines[:j], lines[j][: marker.start()]], marker[1]
        return lines[:i], line.strip()
    return lines, None


class _TableCells(HTMLParser):
    """Keep physical HTML cells in source order. Raw markup preserves merged cells."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(clean_ws("".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def table_blocks(lines):
    """Keep standalone HTML tables together even when cells span blank lines."""
    text = "\n".join(lines)
    cursor = 0
    for m in re.finditer(
        r"^[ \t]*<table\b.*?</table\s*>[ \t]*$", text, re.I | re.M | re.S
    ):
        first = text.count("\n", 0, m.start())
        for a, b, raw in markdown_blocks(lines[cursor:first]):
            yield cursor + a, cursor + b, raw
        last = first + m[0].count("\n") + 1
        yield first + 1, last, m[0].strip()
        cursor = last
    for a, b, raw in markdown_blocks(lines[cursor:]):
        yield cursor + a, cursor + b, raw


def markdown_blocks(lines):
    """Yield paragraphs with their original one-based offsets within the excerpt."""
    pending = []
    start = 0
    for number, line in enumerate(lines, 1):
        raw = line.strip()
        boundary = bool(re.match(r"^(?:#{1,6}\s|[-*•]\s|\d+\.\s|---$|\$\{\}\^)", raw))
        if (not raw or boundary) and pending:
            yield start, number - 1, " ".join(pending)
            pending = []
        if raw:
            if not pending:
                start = number
            pending.append(raw)
            if raw == "---" or raw.startswith("#"):
                yield start, number, " ".join(pending)
                pending = []
    if pending:
        yield start, len(lines), " ".join(pending)


def ingest_markdown_intro(
    doc_id: str,
    work_id: str,
    md_path: Path,
    bundle_dir: Path,
    start_heading: str,
    next_heading: str,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    raw_bytes = md_path.read_bytes()
    lines = raw_bytes.decode("utf-8").splitlines()

    start_idx = (
        next(
            (
                i
                for i, l in enumerate(lines)
                if l.strip().lower() == start_heading.strip().lower()
            ),
            None,
        )
        if start_heading
        else 0
    )
    end_idx = (
        next(
            (
                i
                for i, l in enumerate(lines)
                if start_idx is not None
                and i > start_idx
                and l.strip().lower() == next_heading.strip().lower()
            ),
            None,
        )
        if next_heading
        else len(lines)
    )
    if start_idx is None or end_idx is None:
        raise ValueError(
            f"{doc_id}: could not locate headings {start_heading!r} -> {next_heading!r}"
        )

    intro_lines, recovered_end = checked_intro_lines(lines[start_idx:end_idx])
    nodes: dict[str, list[dict[str, Any]]] = {
        "citations": [],
        "equations": [],
        "crossrefs": [],
        "footnotes": [],
    }
    counters = {"citation": 0, "equation": 0, "crossref": 0}
    blocks: list[dict[str, Any]] = []
    stripped_noise: list[dict[str, Any]] = []

    in_footnote_hr = False
    list_group_counter = 0
    current_list_group: str | None = None
    block_num = 0

    pieces = list(table_blocks(intro_lines))
    tables, positions = [], []
    captions, consumed = {}, set()
    caption = re.compile(r"^Table\s+(\d+|[IVX]+)\s*[:.]\s+\S", re.I)
    for i, (_, _, raw) in enumerate(pieces):
        if re.match(r"^<table\b", raw, re.I) and re.search(r"</table\s*>$", raw, re.I):
            for j in (i - 1, i + 1):
                if (
                    0 <= j < len(pieces)
                    and j not in consumed
                    and (match := caption.match(pieces[j][2]))
                ):
                    captions[i] = (match[1], pieces[j][2], pieces[j][0])
                    consumed.add(j)
                    break
            captions.setdefault(i, (None, None, None))

    for i, (first, last, raw) in enumerate(pieces):
        if i in consumed:
            continue
        src_line = (
            start_idx
            + first
            - 1
            + metadata.get("source_extra", {}).get("source_first_line", 1)
        )
        span = {"file": md_path.name, "line": src_line}
        if first != last:
            span["end_line"] = src_line + last - first
        if i in captions:
            number, label, label_line = captions[i]
            aid = f"table_{number}" if number else f"table_md_{src_line}"
            if any(t["id"] == aid for t in tables):
                aid = f"table_md_{src_line}"
            cells = _TableCells()
            cells.feed(raw)
            cells.close()
            tables.append(
                dict(
                    id=aid,
                    caption=label,
                    headers=[],
                    rows=cells.rows,
                    markdown=raw,
                    source_spans=[span],
                    caption_line=src_line + label_line - first if label_line else None,
                )
            )
            positions.append(
                dict(
                    asset_id=aid,
                    kind="table",
                    placement="in_intro_source",
                    after_block=blocks[-1]["block_id"] if blocks else None,
                )
            )
            current_list_group = None
            continue
        s = raw.strip()
        if not s:
            continue
        if s == "---":
            in_footnote_hr = not in_footnote_hr
            stripped_noise.append({"kind": "artifact", "text": "---", "page": None})
            continue
        # Detect footnote block inside --- ... ---
        fn_m = re.match(r"^\$\{\}\^\{(\d+)\}\$\s*(.+)$", s)
        if in_footnote_hr or fn_m:
            if fn_m:
                nodes["footnotes"].append(
                    {
                        "id": f"fn{fn_m.group(1)}",
                        "marker": fn_m.group(1),
                        "text": clean_ws(fn_m.group(2)),
                        "source_line": src_line,
                    }
                )
                stripped_noise.append({"kind": "footnote_raw", "text": s, "page": None})
                continue

        # Only repair obvious mid-morpheme PDF line-wrap hyphens (e.g. reparameteriza-tion)
        s = re.sub(
            r"\b([a-z]+(?:iza|isa|ica|ula|ita))-(tions?)\b",
            r"\1\2",
            s,
        )
        s = clean_ws(s)

        hm = re.match(r"^(#{1,6})\s+(.+)$", s)
        lm = re.match(r"^([-*•]|\d+\.)\s+(.+)$", s)

        block_num += 1
        bid = f"b{block_num:02d}"
        if hm:
            current_list_group = None
            blocks.append(
                {
                    "block_id": bid,
                    "type": "heading",
                    "level": len(hm.group(1)),
                    "segments": [{"t": "text", "v": hm.group(2).strip()}],
                    "source_spans": [span],
                }
            )
        elif lm:
            if current_list_group is None:
                list_group_counter += 1
                current_list_group = f"lg{list_group_counter}"
            segs = tokenize_inline_nodes(
                lm.group(2).strip(), nodes, counters, parse_latex_math=True
            )
            blocks.append(
                {
                    "block_id": bid,
                    "type": "list_item",
                    "list_group_id": current_list_group,
                    "list_marker": lm.group(1),
                    "segments": segs,
                    "source_spans": [span],
                }
            )
        else:
            current_list_group = None
            segs = tokenize_inline_nodes(s, nodes, counters, parse_latex_math=True)
            blocks.append(
                {
                    "block_id": bid,
                    "type": "paragraph",
                    "segments": segs,
                    "source_spans": [span],
                }
            )

    # Page footnotes can follow the next section in a text export.
    defined = {n["id"] for n in nodes["footnotes"]}
    referenced = {
        s["ref"]
        for b in blocks
        for s in b["segments"]
        if s.get("kind") == "footnote_ref"
    }
    unresolved = []
    for ref in sorted(referenced - defined):
        marker = ref.removeprefix("fn")
        prefix = "${}^{" + marker + "}$"
        definitions = [
            (i, line.strip()[len(prefix) :].strip())
            for i, line in enumerate(lines)
            if line.strip().startswith(prefix) and line.strip()[len(prefix) :].strip()
        ]
        if len(definitions) == 1:
            i, text = definitions[0]
            nodes["footnotes"].append(
                dict(
                    id=ref,
                    marker=marker,
                    text=text,
                    source_line=i
                    + metadata.get("source_extra", {}).get("source_first_line", 1),
                )
            )
        else:
            # Keep the original marker as text when no unique note is available.
            unresolved.append(ref)
            for b in blocks:
                for i, seg in enumerate(b["segments"]):
                    if seg.get("kind") == "footnote_ref" and seg["ref"] == ref:
                        b["segments"][i] = dict(t="text", v=seg["surface"])
    content = {
        "schema_version": "bundle-v1",
        "doc_id": doc_id,
        "blocks": blocks,
        "asset_positions": positions,
        "stripped_noise": stripped_noise,
    }
    baseline_words = len(" ".join(intro_lines).split())
    qa = run_bundle_qa(
        content, nodes, tables, [], baseline_words, mentions=metadata.get("mentions", ())
    )
    if recovered_end:
        qa["warnings"].append(f"registered_end_crosses_section: {recovered_end}")
        if qa["status"] == "pass":
            qa["status"] = "warn"
    if unresolved:
        qa["warnings"].append(
            "footnote_definition_unavailable: " + ", ".join(unresolved)
        )
        if qa["status"] == "pass":
            qa["status"] = "warn"
    manifest = {
        "schema_version": "bundle-v1",
        "doc_id": doc_id,
        "work_id": work_id,
        "version_role": metadata.get("version_role", "submitted"),
        "ingest_route": "markdown",
        "parser_engine": "route_markdown_v1",
        "source": {
            "kind": "markdown",
            "filename": md_path.name,
            "sha256": metadata.get("source_sha256") or sha256_bytes(raw_bytes),
            **metadata.get("source_extra", {}),
        },
        "qa": qa,
    }
    write_bundle(bundle_dir, manifest, content, nodes, tables, [])
    return manifest
