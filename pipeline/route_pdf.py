"""Route A: PDF -> Docling (layout, TableFormer, figures, reading order) -> Unified Document Bundle v1."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import DocItemLabel

from .models import (
    clean_ws,
    join_wrapped_lines,
    render_table_markdown,
    run_bundle_qa,
    write_bundle,
)
from .sources import digest
from .route_markdown import tokenize_inline_nodes
from .pdf_layout import (
    LayoutItem,
    NUMBERED_CAPTION,
    adjacent_panel_label,
    panel_regions,
    restore_compounds,
    wrapped_compounds,
)


def _norm_heading(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", s).casefold() if c.isalnum()
    )


def make_docling_converter(
    do_formula: bool = False, artifacts_path: Path | None = None
) -> DocumentConverter:
    opts = PdfPipelineOptions(artifacts_path=artifacts_path)
    opts.do_ocr = False
    opts.do_table_structure = True
    opts.do_formula_enrichment = do_formula
    opts.generate_picture_images = True
    opts.generate_page_images = True
    opts.generate_table_images = True
    opts.images_scale = 2.0
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
    )


def _is_intro_start(text: str, expected_heading: str | None) -> bool:
    t = text.strip()
    nt = _norm_heading(t)
    if not nt:
        return False
    if expected_heading:
        ne = _norm_heading(expected_heading)
        if nt == ne or nt.endswith("introduction") or ne in nt:
            return True
    return bool(re.fullmatch(r"(?:[1i]+\.?\s*)?introduction(?:\s+and\s+.*)?", t, re.I))


def restore_intro_column(items, page, width, expected):
    """Docling sometimes emits the right column before the left-column abstract."""
    middle = width / 2
    intro = next(
        (
            i
            for i, (item, spans, text) in enumerate(items)
            if spans[0]["page"] == page
            and spans[0]["bbox"][2] <= middle
            and item.label in (DocItemLabel.SECTION_HEADER, DocItemLabel.TITLE)
            and _is_intro_start(text, expected)
        ),
        None,
    )
    if intro is None:
        return items
    top = min(
        (
            s[0]["bbox"][1]
            for _, s, t in items[: intro + 1]
            if s[0]["page"] == page
            and s[0]["bbox"][2] <= middle
            and _norm_heading(t) == "abstract"
        ),
        default=items[intro][1][0]["bbox"][1],
    )
    moved = [
        i
        for i, (_, s, _) in enumerate(items[:intro])
        if s[0]["page"] == page
        and s[0]["bbox"][0] >= middle
        and s[0]["bbox"][1] >= top - 6
    ]
    if not moved:
        return items
    end = next(
        (
            i
            for i in range(intro + 1, len(items))
            if items[i][1][0]["page"] != page or items[i][1][0]["bbox"][0] >= middle
        ),
        len(items),
    )
    displaced = set(moved)
    return (
        [item for i, item in enumerate(items[:end]) if i not in displaced]
        + [items[i] for i in moved]
        + items[end:]
    )


def _is_next_section(text: str, expected_next: str | None, label: Any) -> bool:
    t = text.strip()
    nt = _norm_heading(t)
    if not nt:
        return False
    # Never stop on subsection headings like 1.1, 1.2, I-A
    if re.match(r"^(?:1\.\d+|I-[A-Z])\b", t):
        return False
    if expected_next:
        ne = _norm_heading(expected_next)
        if ne and len(ne) >= 3 and (nt == ne or nt.startswith(ne) or ne in nt):
            return True
        # Handle short numeric expected_next like "2"
        if ne in ("2", "ii") and label == DocItemLabel.SECTION_HEADER:
            if re.match(r"^(?:2|II)[\.\s]+", t):
                return True
    if label == DocItemLabel.SECTION_HEADER:
        if re.match(r"^(?:2|II)\.?\s+[A-Za-z]", t):
            return True
        if re.fullmatch(
            r"(?:related\s+works?|background|preliminaries|problem\s+(?:definition|setting|formulation).*|methodology|method|system\s+model)",
            t,
            re.I,
        ):
            return True
    return False


def _detect_inline_unicode_math(text: str) -> str:
    """Wrap obvious Unicode mathematical symbols/expressions in $...$ so inline tokenizer captures them."""
    # Mathematical Italic / Bold / Script unicode block (U+1D400..U+1D7FF) with optional subscripts/digits
    text = re.sub(
        r"([\U0001D400-\U0001D7FF][A-Za-z0-9_\U0001D400-\U0001D7FF]*)", r"$\1$", text
    )
    # Expressions containing mathematical operators like ∈, ∀, ∃, ≤, ≥, ≈, ⊤, ⊙, ∑
    text = re.sub(r"([A-Za-z0-9_]+\s*[∈∉≤≥≈≠≡⊂⊆→↦]\s*[A-Za-z0-9_]+)", r"$\1$", text)
    return text


def _should_stitch_paragraph(prev_block: dict[str, Any] | None, next_text: str) -> bool:
    if prev_block is None or prev_block["type"] not in ("paragraph", "list_item"):
        return False
    prev_txt = "".join(
        s["v"] if s["t"] == "text" else s["surface"] for s in prev_block["segments"]
    ).rstrip()
    if not prev_txt or not next_text:
        return False
    if (
        prev_txt.endswith((",", ";", "，", "；"))
        or re.search(r"\b(?:and|or|but)$", prev_txt, re.I)
    ) and (next_text[0].islower() or next_text[0] in "[(（"):
        return True
    if prev_txt[-1] not in '.!?:;"”’)]' and (
        next_text[0].islower() or next_text[0] in ",);:"
    ):
        return True
    if prev_txt[-1] in ")]" and next_text[0].islower():
        return True
    return False


AFFILIATION_LINE_RE = re.compile(
    r"(?:[\w.\-+]+@[\w\-]+\.[\w.\-]+)|"
    r"(?:^\d+\s+(?:Department|Faculty|Institute|School|University|Université|College|Center|Centre|Laboratory|Lab|Archimedes|Athena)\b)|"
    r"(?:^(?:B|✉|∗|\*)\s+[A-Z][a-z]+\s+[A-Z][a-z]+)",
)


def _is_page1_affiliation_noise(text: str, page: int | None) -> bool:
    if page != 1:
        return False
    if "@" in text and len(text.split()) <= 16:
        return True
    if AFFILIATION_LINE_RE.search(text) and len(text.split()) <= 28:
        return True
    # Short bare person name line right next to affiliation block (e.g. "Giannis Alonistiotis ...")
    return False


def _extract_docling_table(
    item: Any, doc: Any, tab_num: int, bundle_dir: Path
) -> dict[str, Any]:
    tid = f"table_{tab_num}"
    caption = ""
    if hasattr(item, "caption_text"):
        try:
            caption = clean_ws(item.caption_text(doc)).strip()
        except Exception:
            caption = ""
    # Extract number from caption if present (e.g. "Table 1: ...")
    m_num = re.search(r"\bTable\s+(\d+|[IVX]+)\b", caption, re.I)
    num_str = m_num.group(1) if m_num else str(tab_num)
    tid = f"table_{num_str}"

    headers: list[str] = []
    rows: list[list[str]] = []
    md = ""
    try:
        df = item.export_to_dataframe(doc=doc)
        headers = [clean_ws(str(c)).strip() for c in df.columns.tolist()]
        rows = [[clean_ws(str(v)).strip() for v in row] for row in df.values.tolist()]
        md = render_table_markdown(headers, rows)
    except Exception:
        try:
            md = item.export_to_markdown(doc=doc)
        except Exception:
            md = ""

    page = item.prov[0].page_no if getattr(item, "prov", None) else None
    bbox = None
    if getattr(item, "prov", None):
        b = item.prov[0].bbox
        bbox = [round(b.l, 2), round(b.t, 2), round(b.r, 2), round(b.b, 2)]

    out_png = bundle_dir / "tables" / f"{tid}.png"
    png_relpath = None
    try:
        img = item.get_image(doc)
        if img is not None:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_png, format="PNG", optimize=True)
            png_relpath = f"tables/{tid}.png"
    except Exception:
        pass

    return {
        "id": tid,
        "number": num_str,
        "caption": caption or f"Table {num_str}",
        "headers": headers,
        "rows": rows,
        "markdown": md,
        "page": page,
        "bbox": bbox,
        "png_relpath": png_relpath,
        "placement": "in_intro_pages",
    }


def _extract_docling_figure(
    item: Any, doc: Any, fig_num: int, bundle_dir: Path
) -> dict[str, Any]:
    caption = ""
    if hasattr(item, "caption_text"):
        try:
            caption = clean_ws(item.caption_text(doc)).strip()
        except Exception:
            caption = ""
    m_num = re.search(r"\b(?:Fig\.?|Figure)\s*(\d+|[IVX]+)\b", caption, re.I)
    num_str = m_num.group(1) if m_num else str(fig_num)
    fid = f"fig_{num_str}"

    page = item.prov[0].page_no if getattr(item, "prov", None) else None
    bbox = None
    if getattr(item, "prov", None):
        b = item.prov[0].bbox
        bbox = [round(b.l, 2), round(b.t, 2), round(b.r, 2), round(b.b, 2)]

    out_png = bundle_dir / "figures" / f"{fid}.png"
    png_relpath = None
    try:
        img = item.get_image(doc)
        if img is not None:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_png, format="PNG", optimize=True)
            png_relpath = f"figures/{fid}.png"
    except Exception:
        pass

    return {
        "id": fid,
        "number": num_str,
        "caption": caption or f"Figure {num_str}",
        "subcaptions": [],
        "page": page,
        "bbox": bbox,
        "png_relpath": png_relpath,
        "origin": "docling_pdf_crop",
        "placement": "in_intro_pages",
    }


def source_spans(item, doc):
    spans = []
    for prov in getattr(item, "prov", []):
        pg = prov.page_no
        box = prov.bbox.to_top_left_origin(page_height=doc.pages[pg].size.height)
        spans.append(
            {
                "page": pg,
                "bbox": [round(v, 2) for v in (box.l, box.t, box.r, box.b)],
                "coord_origin": "top-left",
            }
        )
    return spans


def caption_locations(path, registered):
    import pymupdf

    found = []
    with pymupdf.open(path) as pdf:
        by_page = {p for pages in registered.values() for p in pages}
        for p in by_page:
            for block in pdf[p - 1].get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)[
                "blocks"
            ]:
                for line in block.get("lines", []):
                    text = "".join(s["text"] for s in line["spans"]).strip()
                    match = re.match(
                        r"^(Figure|Fig\.|Table)\s+([0-9]+|[IVXLCDM]+)\s*[:.]",
                        text,
                        re.I,
                    )
                    if not match:
                        continue
                    kind = "table" if match[1].lower() == "table" else "figure"
                    if p in registered.get(kind + ":" + match[2], []):
                        found.append((p, kind, match[2], line["bbox"], text))
    return found


def caption_neighbor(captions, page, kind, box):
    matches = []
    for p, k, num, b, text in captions:
        if p != page or k != kind or min(b[2], box[2]) <= max(b[0], box[0]):
            continue
        distance = min(abs(b[1] - box[3]), abs(b[3] - box[1]))
        if distance <= 40:
            matches.append((distance, num, text))
    matches.sort()
    if matches and (len(matches) == 1 or matches[1][0] - matches[0][0] > 5):
        return matches[0][1:]
    return None


def ingest_pdf_intro(
    doc_id, work_id, pdf_path, bundle_dir, converter, metadata, baseline_words=None
):
    from importlib.metadata import version
    import pymupdf
    from .regions import add_page_crops, within_region

    intro_pages = metadata["intro_pages"]
    caption_pages = metadata.get("caption_pages", {})
    regions = [dict(r) for r in metadata.get("regions", [])]
    wanted_pages = set(intro_pages)
    wanted_pages.update(p for pages in caption_pages.values() for p in pages)
    wanted_pages.update(r["page"] for r in regions)
    result = converter.convert(
        pdf_path, page_range=(min(wanted_pages), max(wanted_pages))
    )
    if result.status.value != "success":
        raise ValueError(f"{doc_id}: incomplete PDF conversion ({result.status.value})")
    doc = result.document
    blocks, positions, noise, tables, figures, native = [], [], [], [], [], []
    nodes = {k: [] for k in ("citations", "equations", "crossrefs", "footnotes")}
    counters = {"citation": 0, "equation": 0, "crossref": 0}
    started = finished = False
    group = 0
    current_group = None
    seen_assets = set()
    copyright_box = None
    front_matter_column = None
    captions = caption_locations(pdf_path, caption_pages)
    compounds = wrapped_compounds(pdf_path, intro_pages)
    items = []
    layout = {}
    for item, _ in doc.iterate_items():
        spans = source_spans(item, doc)
        if not spans:
            continue
        page, box = spans[0]["page"], spans[0]["bbox"]
        text = join_wrapped_lines((getattr(item, "text", "") or "").splitlines())
        text = restore_compounds(text, box, compounds.get(page, []))
        cap = (
            clean_ws(item.caption_text(doc) or "").strip()
            if item.label == DocItemLabel.PICTURE
            else ""
        )
        layout.setdefault(page, []).append(
            LayoutItem(item.label.value, tuple(box), text, cap)
        )
        items.append((item, spans, text))
    first_page = min(intro_pages)
    items = restore_intro_column(items, first_page, doc.pages[first_page].size.width, metadata.get("heading"))
    candidates = []
    for page, page_items in layout.items():
        for group_region in panel_regions(page, page_items):
            known = next(
                (
                    r
                    for r in regions
                    if r["page"] == page and r["id"] == group_region["id"]
                ),
                None,
            )
            if known:
                known.update(
                    component_bboxes=group_region["component_bboxes"],
                    subcaptions=group_region["subcaptions"],
                )
            else:
                candidates.append(group_region)
    all_regions = regions + candidates
    for item, spans, text in items:
        label = item.label
        page = spans[0]["page"]
        box = spans[0]["bbox"]
        region = within_region(page, box, all_regions)
        if (
            started
            and page == min(intro_pages)
            and label == DocItemLabel.SECTION_HEADER
            and _norm_heading(text)
            in {"abstract", "ccsconcepts", "keywords", "acmreferenceformat"}
        ):
            front_matter_column = box[:]
        if (
            front_matter_column
            and page == min(intro_pages)
            and box[1] >= front_matter_column[1] - 1
            and abs(box[0] - front_matter_column[0]) < 20
        ):
            noise.append(dict(kind="artifact", text=text, **spans[0]))
            continue
        if page == 1 and text.startswith("Permission to make digital or hard copies"):
            copyright_box = box
        if (
            page == 1
            and copyright_box
            and box[1] >= copyright_box[1] - 1
            and abs(box[0] - copyright_box[0]) < 12
        ):
            noise.append(dict(kind="footer", text=text, **spans[0]))
            continue
        if label in (DocItemLabel.PICTURE, DocItemLabel.TABLE):
            kind = "figure" if label == DocItemLabel.PICTURE else "table"
            cap = clean_ws(item.caption_text(doc) or "").strip()
            num = re.search(
                r"\b(?:fig(?:ure)?\.?|table)\s+(\d+|[IVXLCDM]+)\b", cap, re.I
            )
            number = num.group(1) if num else None
            neighbor = (
                caption_neighbor(captions, page, kind, box) if not number else None
            )
            if neighbor:
                number, cap = neighbor
            key = f"{kind}:{number}"
            fullpage = page in intro_pages
            if region:
                if (
                    region.get("origin") == "docling_caption_cluster"
                    and region not in regions
                ):
                    registered = page in caption_pages.get(
                        "figure:" + region["id"][4:], []
                    )
                    if kind != "figure" or not (
                        registered or (fullpage and started and not finished)
                    ):
                        continue
                    region["placement"] = (
                        "referenced_by_intro"
                        if finished or not fullpage
                        else "in_intro_pages"
                        if started
                        else "teaser_before_intro"
                    )
                    regions.append(region)
                    positions.append(
                        dict(
                            asset_id=region["id"],
                            kind=kind,
                            page=page,
                            in_intro_pages=fullpage,
                            placement=region["placement"],
                            after_block=blocks[-1]["block_id"] if blocks else None,
                        )
                    )
                native.append(
                    dict(
                        observed=kind, page=page, bbox=box, matched_region=region["id"]
                    )
                )
                if region["kind"] != kind or kind == "figure":
                    continue
                number = region["id"].split("_", 1)[1]
            elif (
                not fullpage or finished or not started
            ) and page not in caption_pages.get(key, []):
                continue
            elif not cap and (box[2] - box[0] < 70 or box[3] - box[1] < 38):
                continue
            if not number:
                # An unnumbered crop cannot resolve a numbered citation.
                number = "unnumbered" + str(len(seen_assets) + 1)
            aid = ("fig_" if kind == "figure" else "table_") + number
            if aid in seen_assets:
                continue
            seen_assets.add(aid)
            record = (
                _extract_docling_figure if kind == "figure" else _extract_docling_table
            )(item, doc, number, bundle_dir)
            # Use the physical figure/table number (never an ordinal fallback for a cross-reference).
            if neighbor:
                record["caption"] = cap
            old_path = record.get("png_relpath")
            if old_path and record["id"] != aid:
                target = Path(old_path).with_name(aid + ".png")
                (bundle_dir / old_path).replace(bundle_dir / target)
                record["png_relpath"] = target.as_posix()
            placement = (
                region["placement"]
                if region
                else (
                    "referenced_by_intro"
                    if not fullpage or finished
                    else "teaser_before_intro"
                    if not started
                    else "in_intro_pages"
                )
            )
            record.update(
                id=aid,
                number=number,
                bbox=box,
                coord_origin="top-left",
                placement=placement,
            )
            (figures if kind == "figure" else tables).append(record)
            positions.append(
                dict(
                    asset_id=aid,
                    kind=kind,
                    after_block=blocks[-1]["block_id"] if blocks else None,
                    page=page,
                    in_intro_pages=fullpage,
                    placement=placement,
                )
            )
            continue
        if page not in intro_pages or finished:
            continue
        if label == DocItemLabel.TEXT and (
            region
            or NUMBERED_CAPTION.match(text)
            or adjacent_panel_label(text, box, layout[page])
        ):
            if started:
                noise.append(dict(kind="artifact", text=text, **spans[0]))
            continue
        if not started:
            if label not in (
                DocItemLabel.SECTION_HEADER,
                DocItemLabel.TITLE,
                DocItemLabel.TEXT,
            ) or not _is_intro_start(text, metadata.get("heading")):
                continue
            started = True
            label = DocItemLabel.SECTION_HEADER
        elif label in (
            DocItemLabel.SECTION_HEADER,
            DocItemLabel.TEXT,
        ) and _is_next_section(text, metadata.get("next_heading"), label):
            # A page number plus the short author line can look like section 2.
            # The registered span still has introduction text on later pages.
            if page == max(intro_pages):
                finished = True
            else:
                noise.append(dict(kind="header", text=text, **spans[0]))
            continue
        if not text and label != DocItemLabel.FORMULA:
            continue
        if (
            label
            in (
                DocItemLabel.PAGE_HEADER,
                DocItemLabel.PAGE_FOOTER,
                DocItemLabel.CAPTION,
            )
            or region
        ):
            noise.append(dict(kind="artifact", text=text, **spans[0]))
            continue
        if _is_page1_affiliation_noise(text, page) or re.fullmatch(
            r"Preprint\.\s*Under review\.|\d{1,3}", text, re.I
        ):
            noise.append(dict(kind="footer", text=text, **spans[0]))
            continue
        if label == DocItemLabel.FOOTNOTE:
            n = len(nodes["footnotes"]) + 1
            nodes["footnotes"].append(
                dict(id=f"fn{n}", marker=str(n), text=text, source_spans=spans)
            )
            continue
        block = dict(block_id=f"b{len(blocks) + 1:02d}", source_spans=spans)
        lm = re.match(r"^([·•●▪◦*]|\d+\.|\([0-9ivx]+\)|[❶-❿])\s+(.+)$", text)
        if label == DocItemLabel.SECTION_HEADER:
            block.update(
                type="heading",
                level=1 if not blocks else 2,
                segments=[{"t": "text", "v": text}],
            )
            current_group = None
        elif label == DocItemLabel.FORMULA:
            counters["equation"] += 1
            eid = f"e{counters['equation']}"
            image = Path("equations") / (eid + ".png")
            (bundle_dir / image).parent.mkdir(exist_ok=True, parents=True)
            with pymupdf.open(pdf_path) as pdf:
                rect = pymupdf.Rect(box)
                raw = (
                    text or clean_ws(pdf[page - 1].get_text("text", clip=rect)).strip()
                )
                pdf[page - 1].get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=rect).save(
                    bundle_dir / image
                )
            text = "[display equation " + eid + "]"
            nodes["equations"].append(
                dict(
                    id=eid,
                    mode="display",
                    syntactic_role="standalone",
                    latex=None,
                    notation="pdf_text",
                    raw_pdf_text=raw,
                    png_relpath=image.as_posix(),
                    symbols=[],
                    source_spans=spans,
                )
            )
            block.update(
                type="display_equation",
                segments=[
                    dict(
                        t="node",
                        ref=eid,
                        kind="equation",
                        role="standalone",
                        surface=text or "[unreadable formula]",
                    )
                ],
            )
            current_group = None
        else:
            body = lm.group(2) if lm else text
            segments = tokenize_inline_nodes(
                _detect_inline_unicode_math(body), nodes, counters
            )
            if label == DocItemLabel.LIST_ITEM or lm:
                if not current_group:
                    group += 1
                    current_group = f"lg{group}"
                block.update(
                    type="list_item",
                    list_group_id=current_group,
                    list_marker=(lm.group(1) if lm else getattr(item, "marker", "-")),
                    segments=segments,
                )
            elif blocks and _should_stitch_paragraph(blocks[-1], body):
                previous = blocks[-1]
                previous["segments"].extend([{"t": "text", "v": " "}, *segments])
                previous["source_spans"].extend(spans)
                continue
            else:
                block.update(type="paragraph", segments=segments)
                current_group = None
        blocks.append(block)
    if len(blocks) < 2:
        raise ValueError(f"{doc_id}: no introduction body at the registered boundary")
    add_page_crops(
        pdf_path,
        bundle_dir,
        tables,
        figures,
        positions,
        regions,
        intro_pages,
        correct_pdf_cells=True,
    )
    content = dict(
        schema_version="bundle-v1",
        doc_id=doc_id,
        blocks=blocks,
        asset_positions=positions,
        stripped_noise=noise,
    )
    manifest = dict(
        schema_version="bundle-v1",
        doc_id=doc_id,
        work_id=work_id,
        version_role=metadata["version_role"],
        ingest_route="pdf_layout",
        parser_engine="docling-" + version("docling"),
        source=dict(
            kind="pdf",
            pdf_sha256=metadata.get("source_sha256") or digest(pdf_path),
            intro_pages=intro_pages,
        ),
        native_detections_in_reviewed_regions=native,
        qa=run_bundle_qa(
            content,
            nodes,
            tables,
            figures,
            baseline_words,
            mentions=metadata.get("mentions", ()),
        ),
    )
    write_bundle(bundle_dir, manifest, content, nodes, tables, figures)
    return manifest
