"""Route B: arXiv / native LaTeX source -> LaTeXML -> Unified Document Bundle v1."""

from __future__ import annotations

import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image

from .models import (
    classify_citation_role,
    classify_equation_role,
    clean_ws,
    extract_math_symbols,
    render_table_markdown,
    run_bundle_qa,
    write_bundle,
)

LTX_NS = "http://dlmf.nist.gov/LaTeXML"
NS = {"l": LTX_NS}
SHIMS_LTXML = Path(__file__).resolve().parent / "shims.ltxml"


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def find_main_tex(tex_dir: Path) -> Path:
    candidates: list[tuple[int, Path]] = []
    for p in tex_dir.rglob("*.tex"):
        depth = len(p.relative_to(tex_dir).parts)
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if r"\documentclass" in txt and r"\begin{document}" in txt:
            score = depth * 10 + (
                0 if p.name in ("main.tex", "paper.tex", "ms.tex") else 5
            )
            candidates.append((score, p))
    if not candidates:
        raise FileNotFoundError(f"No main .tex with \\documentclass found in {tex_dir}")
    candidates.sort(key=lambda x: (x[0], str(x[1])))
    return candidates[0][1]


def run_latexml(
    main_tex: Path, out_xml: Path, log_path: Path, timeout_s: int = 60
) -> None:
    """Compile LaTeX to LaTeXML XML, isolating from incompatible system TeXLive expl3."""
    env = os.environ.copy()
    env["TEXMF"] = "/nonexistent"
    env["TEXMFCNF"] = "/nonexistent"
    cmd = [
        "latexml",
        "--quiet",
        "--nocomments",
        f"--preload={SHIMS_LTXML}",
        f"--log={log_path}",
        f"--dest={out_xml}",
        str(main_tex),
    ]
    subprocess.run(
        cmd,
        env=env,
        cwd=str(out_xml.parent),
        check=True,
        timeout=timeout_s,
        capture_output=True,
    )


def parse_bbl_entries(tex_dir: Path) -> dict[str, dict[str, Any]]:
    """Parse .bbl files to map bibtex keys to exact bibliography index & raw metadata."""
    entries: dict[str, dict[str, Any]] = {}
    bbl_files = sorted(tex_dir.glob("*.bbl")) or sorted(tex_dir.rglob("*.bbl"))
    if not bbl_files:
        return entries
    txt = bbl_files[0].read_text(encoding="utf-8", errors="ignore")
    pat = re.compile(r"\\bibitem(?:\[([^\]]*)\])?\{([^}]+)\}")
    matches = list(pat.finditer(txt))
    for idx, m in enumerate(matches, 1):
        opt = m.group(1)
        key = m.group(2).strip()
        end_pos = matches[idx].start() if idx < len(matches) else len(txt)
        body = clean_ws(
            re.sub(r"\\[a-zA-Z]+\*?(\{[^}]*\})?", " ", txt[m.end() : end_pos])
        )[:240]
        entries[key] = {
            "num": idx,
            "opt_label": clean_ws(opt) if opt else None,
            "raw_entry": body.strip(),
        }
    return entries


def _render_cite_text(
    cite_el: ET.Element, bbl: dict[str, dict[str, Any]]
) -> tuple[str, list[dict[str, Any]]]:
    bibrefs_els = cite_el.findall(".//l:bibref", NS)
    keys: list[str] = []
    for br in bibrefs_els:
        for k in (br.get("bibrefs") or "").split(","):
            if k.strip():
                keys.append(k.strip())
    items: list[dict[str, Any]] = []
    nums: list[str] = []
    for k in keys:
        entry = bbl.get(k)
        if entry:
            nums.append(str(entry["num"]))
            items.append(
                {
                    "key": k,
                    "raw_label": str(entry["num"]),
                    "bbl_entry": entry["raw_entry"],
                }
            )
        else:
            nums.append(k)
            items.append({"key": k, "raw_label": k})
    rendered = clean_ws("".join(cite_el.itertext())).strip()
    if rendered and rendered not in ("[]", "()", ","):
        surface = rendered
    else:
        surface = f"[{', '.join(nums)}]" if nums else "[?]"
    return surface, items


def _element_plain_text(
    el: ET.Element,
    bbl: dict[str, dict[str, Any]] | None = None,
    skip_tags: set[str] | None = None,
) -> str:
    skip = skip_tags or set()
    bbl_map = bbl or {}
    parts: list[str] = []

    def walk(node: ET.Element) -> None:
        lname = _local(node.tag)
        if lname in skip:
            return
        if lname == "ERROR":
            return
        if lname == "Math":
            tex = node.get("tex") or "".join(node.itertext())
            parts.append(f"${tex.strip()}$")
            return
        if lname == "cite":
            surf, _ = _render_cite_text(node, bbl_map)
            parts.append(surf)
            return
        if lname == "tag":
            txt = clean_ws("".join(node.itertext())).strip()
            close = node.get("close") or ": "
            if txt:
                parts.append(txt + close)
            return
        if node.text:
            parts.append(node.text)
        for ch in node:
            walk(ch)
            if ch.tail:
                parts.append(ch.tail)

    walk(el)
    return clean_ws("".join(parts)).strip()


def build_label_index(root: ET.Element) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for el in root.iter():
        labels_attr = el.get("labels")
        if not labels_attr:
            continue
        lname = _local(el.tag)
        refnum = el.get("refnum")
        if not refnum:
            tag_el = el.find("l:tags/l:tag[@role='refnum']", NS)
            if tag_el is not None:
                refnum = "".join(tag_el.itertext()).strip()
        for tok in labels_attr.split():
            clean_lbl = tok.removeprefix("LABEL:")
            index[tok] = {"kind": lname, "refnum": refnum, "el": el, "label": clean_lbl}
            index[clean_lbl] = index[tok]
    return index


def _extract_tabular(
    table_el: ET.Element, bbl: dict[str, dict[str, Any]]
) -> tuple[list[str], list[list[str]]]:
    """Extract LaTeXML <tabular> respecting colspan, rowspan, multi-row headers, and visual sub-rows."""
    tabular = table_el.find(".//l:tabular", NS)
    if tabular is None:
        return [], []
    trs = tabular.findall(".//l:tr", NS)
    if not trs:
        return [], []

    # Build 2D cell grid with rowspan/colspan occupancy
    grid: list[list[dict[str, Any] | None]] = []
    row_meta: list[dict[str, Any]] = []

    for r_idx, tr in enumerate(trs):
        while len(grid) <= r_idx:
            grid.append([])
        tds = tr.findall("l:td", NS)
        has_top_rule = any("t" in (td.get("border") or "") for td in tds)
        has_double_top = any("tt" in (td.get("border") or "") for td in tds)
        is_thead = any(td.get("thead") for td in tds)
        all_bold = bool(tds) and all(
            (
                td.find("l:text[@font='bold']", NS) is not None
                or not _element_plain_text(td, bbl=bbl)
            )
            for td in tds
        )
        max_rowspan = max((int(td.get("rowspan") or "1") for td in tds), default=1)
        row_meta.append(
            {
                "has_top_rule": has_top_rule,
                "has_double_top": has_double_top,
                "is_thead": is_thead,
                "all_bold": all_bold,
                "max_rowspan": max_rowspan,
            }
        )

        c_idx = 0
        for td in tds:
            while c_idx < len(grid[r_idx]) and grid[r_idx][c_idx] is not None:
                c_idx += 1
            colspan = int(td.get("colspan") or "1")
            rowspan = int(td.get("rowspan") or "1")
            val = _element_plain_text(td, bbl=bbl)
            val = (
                val.replace("$\\checkmark$", "✓")
                .replace("$\\times$", "✗")
                .replace("$\\ding{51}$", "✓")
                .replace("$\\ding{55}$", "✗")
            )
            for dr in range(rowspan):
                while len(grid) <= r_idx + dr:
                    grid.append([])
                while len(grid[r_idx + dr]) < c_idx + colspan:
                    grid[r_idx + dr].append(None)
                for dc in range(colspan):
                    grid[r_idx + dr][c_idx + dc] = {
                        "text": val if (dr == 0 and dc == 0) else "",
                        "cont_row": dr > 0,
                        "cont_col": dc > 0,
                    }
            c_idx += colspan

    ncols = max((len(r) for r in grid), default=0)
    if ncols == 0:
        return [], []
    for r in grid:
        while len(r) < ncols:
            r.append({"text": "", "cont_row": False, "cont_col": False})

    for row in grid:
        for i, cell in enumerate(row):
            if cell is None:
                row[i] = {"text": "", "cont_row": False, "cont_col": False}

    # Identify header rows: rows before first body top-rule (single 't' after row 0) OR marked thead/all_bold
    header_end = 1
    for i in range(1, len(row_meta)):
        if row_meta[i]["has_top_rule"] and not row_meta[i]["has_double_top"]:
            header_end = i
            break
        if row_meta[i]["is_thead"] or (
            i == 1 and row_meta[0]["all_bold"] and row_meta[1]["all_bold"]
        ):
            header_end = i + 1
        else:
            break

    # Collapse multi-line header rows into single column labels
    headers: list[str] = []
    for c in range(ncols):
        parts = [
            grid[r][c]["text"].strip()
            for r in range(header_end)
            if grid[r][c]["text"].strip()
        ]
        headers.append(" ".join(parts))

    # Collapse continuation sub-rows (rows where >=1 column has cont_row=True from a rowspan above)
    body_rows: list[list[str]] = []
    for r in range(header_end, len(grid)):
        row_cells = grid[r]
        if not any(cell["text"].strip() for cell in row_cells):
            continue
        is_subrow = any(cell["cont_row"] for cell in row_cells)
        if is_subrow and body_rows:
            for c in range(ncols):
                extra = row_cells[c]["text"].strip()
                if extra:
                    body_rows[-1][c] = (body_rows[-1][c] + " " + extra).strip()
        else:
            body_rows.append([cell["text"].strip() for cell in row_cells])

    return headers, body_rows


def render_graphics_composite(
    tex_dir: Path, graphic_rels: list[str], out_png: Path
) -> bool:
    """Render one or multiple LaTeX source graphics (.pdf/.png/.jpg) into a clean composite PNG."""
    imgs: list[Image.Image] = []
    for rel in graphic_rels:
        candidates = [tex_dir / rel]
        if not candidates[0].suffix:
            for ext in (".pdf", ".png", ".jpg", ".jpeg"):
                candidates.append(tex_dir / (rel + ext))
        src = next(
            (
                p
                for p in candidates
                if p.resolve().is_relative_to(tex_dir.resolve()) and p.is_file()
            ),
            None,
        )
        if src is None:
            continue
        if src.suffix.lower() == ".pdf":
            doc = pymupdf.open(src)
            pix = doc[0].get_pixmap(dpi=180)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            doc.close()
            imgs.append(img)
        elif src.suffix.lower() in (".png", ".jpg", ".jpeg"):
            imgs.append(Image.open(src).convert("RGB"))
    if not imgs:
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if len(imgs) == 1:
        imgs[0].save(out_png, format="PNG", optimize=True)
        return True
    # Composite subfigures vertically with clean white padding
    pad = 16
    target_w = max(im.width for im in imgs)
    resized = []
    for im in imgs:
        if im.width != target_w:
            new_h = max(1, int(im.height * (target_w / im.width)))
            im = im.resize((target_w, new_h), Image.Resampling.LANCZOS)
        resized.append(im)
    total_h = sum(im.height for im in resized) + pad * (len(resized) - 1)
    canvas = Image.new("RGB", (target_w, total_h), (255, 255, 255))
    y = 0
    for im in resized:
        canvas.paste(im, (0, y))
        y += im.height + pad
    canvas.save(out_png, format="PNG", optimize=True)
    return True


def _asset_number(number, fallback):
    value = number or str(fallback)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise ValueError(f"unsupported asset number {value!r}")
    return value


def _extract_figure_asset(
    fig_el: ET.Element,
    fig_num_fallback: int,
    tex_dir: Path,
    bundle_dir: Path,
    bbl: dict[str, dict[str, Any]],
    caption_pages: dict[str, list[int]],
    placement: str,
) -> dict[str, Any]:
    refnum = fig_el.get("refnum")
    if not refnum:
        tag_el = fig_el.find("l:tags/l:tag[@role='refnum']", NS)
        if tag_el is not None:
            refnum = "".join(tag_el.itertext()).strip()
    num_str = _asset_number(refnum, fig_num_fallback)
    fid = f"fig_{num_str}"

    direct_caps = fig_el.findall("l:caption", NS)
    all_subfigs = [sf for sf in fig_el.findall(".//l:figure", NS) if sf is not fig_el]
    subcaptions = [
        _element_plain_text(sc, bbl=bbl)
        for sf in all_subfigs
        if (sc := sf.find("l:caption", NS)) is not None
    ]
    if direct_caps:
        caption = _element_plain_text(direct_caps[0], bbl=bbl)
    elif subcaptions:
        caption = f"Figure {num_str}: " + " ".join(subcaptions)
    else:
        caption = f"Figure {num_str}"

    graphics = list(
        dict.fromkeys(
            g.get("graphic")
            for g in fig_el.findall(".//l:graphics", NS)
            if g.get("graphic")
        )
    )
    out_png = bundle_dir / "figures" / f"{fid}.png"
    png_relpath: str | None = None
    origin = "none"
    page_num = (caption_pages.get(f"figure:{num_str}") or [None])[0]

    # Retain source graphics when no reviewed same-edition crop is available.
    if graphics and render_graphics_composite(tex_dir, graphics, out_png):
        png_relpath = f"figures/{fid}.png"
        origin = (
            "latex_source_composite" if len(graphics) > 1 else "latex_source_graphic"
        )

    return {
        "id": fid,
        "number": num_str,
        "labels": (fig_el.get("labels") or "").split(),
        "caption": caption,
        "subcaptions": subcaptions,
        "source_graphics": graphics,
        "page": page_num,
        "bbox": None,
        "png_relpath": png_relpath,
        "origin": origin,
        "placement": placement,
    }


def _extract_table_asset(
    tab_el: ET.Element,
    tab_num_fallback: int,
    bbl: dict[str, dict[str, Any]],
    caption_pages: dict[str, list[int]],
    placement: str,
) -> dict[str, Any]:
    refnum = tab_el.get("refnum")
    if not refnum:
        tag_el = tab_el.find("l:tags/l:tag[@role='refnum']", NS)
        if tag_el is not None:
            refnum = "".join(tag_el.itertext()).strip()
    num_str = _asset_number(refnum, tab_num_fallback)
    tid = f"table_{num_str}"

    cap_el = tab_el.find("l:caption", NS)
    caption = (
        _element_plain_text(cap_el, bbl=bbl)
        if cap_el is not None
        else f"Table {num_str}"
    )
    headers, rows = _extract_tabular(tab_el, bbl)
    md = render_table_markdown(headers, rows)
    page_num = (caption_pages.get(f"table:{num_str}") or [None])[0]

    return {
        "id": tid,
        "number": num_str,
        "labels": (tab_el.get("labels") or "").split(),
        "caption": caption,
        "headers": headers,
        "rows": rows,
        "source_cells": [
            [
                {
                    "text": _element_plain_text(td, bbl=bbl),
                    "rowspan": int(td.get("rowspan", 1)),
                    "colspan": int(td.get("colspan", 1)),
                }
                for td in tr.findall("l:td", NS)
            ]
            for tr in tab_el.findall(".//l:tabular/l:tr", NS)
        ],
        "markdown": md,
        "page": page_num,
        "bbox": None,
        "png_relpath": None,
        "placement": placement,
    }


def _parse_inline_xml(
    container: ET.Element,
    bbl: dict[str, dict[str, Any]],
    label_index: dict[str, dict[str, Any]],
    nodes: dict[str, list[dict[str, Any]]],
    counters: dict[str, int],
    referenced_labels: set[str],
) -> list[dict[str, Any]]:
    raw_segs: list[dict[str, Any]] = []

    def add_text(s: str) -> None:
        if not s:
            return
        val = clean_ws(s)
        if raw_segs and raw_segs[-1]["t"] == "text":
            raw_segs[-1]["v"] += val
        else:
            raw_segs.append({"t": "text", "v": val})

    def prev_text_so_far() -> str:
        return "".join(s["v"] if s["t"] == "text" else s["surface"] for s in raw_segs)

    def walk(el: ET.Element) -> None:
        if el.text:
            add_text(el.text)
        for ch in el:
            lname = _local(ch.tag)
            if lname in ("figure", "table", "tags", "ERROR"):
                pass
            elif lname == "cite":
                cite_cls = ch.get("class") or ""
                surface, items = _render_cite_text(ch, bbl)
                counters["citation"] += 1
                cid = f"c{counters['citation']}"
                tail_preview = clean_ws(ch.tail or "")
                role = classify_citation_role(
                    prev_text_so_far(), tail_preview, surface, cite_macro=cite_cls
                )
                nodes["citations"].append(
                    {
                        "id": cid,
                        "style": role,
                        "surface": surface,
                        "macro": cite_cls,
                        "items": items,
                    }
                )
                raw_segs.append(
                    {
                        "t": "node",
                        "ref": cid,
                        "kind": "citation",
                        "role": role,
                        "surface": surface,
                    }
                )
            elif lname == "Math":
                tex = (ch.get("tex") or "".join(ch.itertext())).strip()
                mode = ch.get("mode") or "inline"
                counters["equation"] += 1
                eid = f"e{counters['equation']}"
                role = classify_equation_role(tex, mode)
                nodes["equations"].append(
                    {
                        "id": eid,
                        "mode": mode,
                        "syntactic_role": role,
                        "latex": tex,
                        "symbols": extract_math_symbols(tex),
                    }
                )
                raw_segs.append(
                    {
                        "t": "node",
                        "ref": eid,
                        "kind": "equation",
                        "role": role,
                        "surface": f"${tex}$",
                    }
                )
            elif lname == "ref":
                lbl = ch.get("labelref") or ""
                href = ch.get("href") or ""
                if href and href.startswith(("http://", "https://")):
                    raw_segs.append(
                        {
                            "t": "node",
                            "ref": href,
                            "kind": "url",
                            "role": "url",
                            "surface": clean_ws("".join(ch.itertext())) or href,
                        }
                    )
                elif lbl:
                    referenced_labels.add(lbl)
                    info = label_index.get(lbl, {})
                    kind_map = {
                        "figure": "figure",
                        "table": "table",
                        "section": "section",
                        "subsection": "section",
                        "equation": "equation",
                        "theorem": "theorem",
                    }
                    rtype = kind_map.get(info.get("kind", ""), "section")
                    refnum = (
                        info.get("refnum")
                        or clean_ws("".join(ch.itertext())).strip()
                        or "?"
                    )
                    prefix = ""
                    if raw_segs and raw_segs[-1]["t"] == "text":
                        m = re.search(
                            r"(\b(?:Figures?|Figs?\.|Tables?|Tabs?\.|Sections?|Secs?\.|Theorems?|Equations?|Eqs?\.))\s*$",
                            raw_segs[-1]["v"],
                            re.I,
                        )
                        if m:
                            prefix = m.group(1) + " "
                            raw_segs[-1]["v"] = raw_segs[-1]["v"][: m.start()]
                            if m.group(1).lower().startswith("fig"):
                                rtype = "figure"
                            elif m.group(1).lower().startswith("tab"):
                                rtype = "table"
                            elif m.group(1).lower().startswith("sec"):
                                rtype = "section"
                            elif m.group(1).lower().startswith("eq"):
                                rtype = "equation"
                    surface = f"{prefix}{refnum}".strip()
                    target_id = (
                        f"fig_{refnum}"
                        if rtype == "figure"
                        else (f"table_{refnum}" if rtype == "table" else None)
                    )
                    counters["crossref"] += 1
                    rid = f"r{counters['crossref']}"
                    role = (
                        "asset_ref" if rtype in ("figure", "table") else "section_ref"
                    )
                    nodes["crossrefs"].append(
                        {
                            "id": rid,
                            "ref_type": rtype,
                            "number": refnum,
                            "labelref": lbl,
                            "surface": surface,
                            "target_id": target_id,
                        }
                    )
                    raw_segs.append(
                        {
                            "t": "node",
                            "ref": rid,
                            "kind": "crossref",
                            "role": role,
                            "surface": surface,
                        }
                    )
                else:
                    walk(ch)
            elif lname == "note" and ch.get("role") == "footnote":
                fn_num = len(nodes["footnotes"]) + 1
                fid = f"fn{fn_num}"
                nodes["footnotes"].append(
                    {
                        "id": fid,
                        "marker": str(fn_num),
                        "text": _element_plain_text(ch, bbl=bbl),
                    }
                )
                raw_segs.append(
                    {
                        "t": "node",
                        "ref": fid,
                        "kind": "footnote_ref",
                        "role": "footnote",
                        "surface": f"[{fn_num}]",
                    }
                )
            else:
                walk(ch)
            if ch.tail:
                add_text(ch.tail)

    walk(container)
    cleaned = [s for s in raw_segs if not (s["t"] == "text" and s["v"] == "")]
    if cleaned and cleaned[0]["t"] == "text":
        cleaned[0]["v"] = cleaned[0]["v"].lstrip()
    if cleaned and cleaned[-1]["t"] == "text":
        cleaned[-1]["v"] = cleaned[-1]["v"].rstrip()
    return cleaned or [{"t": "text", "v": ""}]


def ingest_latex_intro(
    doc_id: str,
    work_id: str,
    tex_dir: Path,
    bundle_dir: Path,
    work_dir: Path,
    metadata: dict[str, Any],
    pdf_path: Path | None = None,
    baseline_words: int | None = None,
) -> dict[str, Any]:
    main_tex = find_main_tex(tex_dir)
    raw_xml = work_dir / f"xml_{doc_id}_v2.xml"
    log_path = work_dir / f"ltx_{doc_id}_v2.log"
    run_latexml(main_tex, raw_xml, log_path)

    root = ET.parse(raw_xml).getroot()
    bbl = parse_bbl_entries(tex_dir)
    label_index = build_label_index(root)

    sections = root.findall(".//l:section", NS)
    intro_sec = next(
        (
            s
            for s in sections
            if (t := s.find("l:title", NS)) is not None
            and "introduction" in _element_plain_text(t, skip_tags={"tag"}).lower()
        ),
        None,
    )
    if intro_sec is None:
        raise ValueError(f"{doc_id}: no <section> found in LaTeXML XML")

    nodes: dict[str, list[dict[str, Any]]] = {
        "citations": [],
        "equations": [],
        "crossrefs": [],
        "footnotes": [],
    }
    counters = {"citation": 0, "equation": 0, "crossref": 0}
    blocks: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    figures: list[dict[str, Any]] = []
    asset_positions: list[dict[str, Any]] = []
    referenced_labels: set[str] = set()
    seen_table_ids: set[str] = set()
    seen_fig_ids: set[str] = set()
    caption_pages = metadata.get("caption_pages", {})

    block_num = 0
    list_group_num = 0

    def next_bid() -> str:
        nonlocal block_num
        block_num += 1
        return f"b{block_num:02d}"

    def last_bid() -> str | None:
        return blocks[-1]["block_id"] if blocks else None

    def process_section(sec: ET.Element, level: int, parent_id=None) -> None:
        nonlocal list_group_num
        xml_id = sec.get("{http://www.w3.org/XML/1998/namespace}id") or parent_id
        t_el = sec.find("l:title", NS)
        if t_el is not None:
            heading_txt = _element_plain_text(t_el, skip_tags={"tag"})
            tag_el = t_el.find("l:tag", NS)
            tag_txt = (
                clean_ws("".join(tag_el.itertext())).strip()
                if tag_el is not None
                else ""
            )
            full_h = f"{tag_txt} {heading_txt}".strip() if tag_txt else heading_txt
            blocks.append(
                {
                    "block_id": next_bid(),
                    "type": "heading",
                    "level": level,
                    "segments": [{"t": "text", "v": full_h}],
                    "source_spans": [
                        {"xml_id": xml_id}
                    ],
                }
            )

        for child in sec:
            lname = _local(child.tag)
            if lname in ("title", "tags"):
                continue
            elif lname in (
                "subsection",
                "subsubsection",
                "paragraph",
                "subparagraph",
                "theorem",
            ):
                process_section(child, level + 1, xml_id)
            elif lname == "figure":
                fig = _extract_figure_asset(
                    child,
                    len(figures) + 1,
                    tex_dir,
                    bundle_dir,
                    bbl,
                    caption_pages,
                    "in_intro_source",
                )
                if fig["id"] not in seen_fig_ids:
                    seen_fig_ids.add(fig["id"])
                    figures.append(fig)
                    asset_positions.append(
                        {
                            "asset_id": fig["id"],
                            "kind": "figure",
                            "after_block": last_bid(),
                            "page": fig["page"],
                            "in_intro_pages": True,
                            "placement": "in_intro_source",
                        }
                    )
            elif lname == "table":
                tab = _extract_table_asset(
                    child, len(tables) + 1, bbl, caption_pages, "in_intro_source"
                )
                if tab["id"] not in seen_table_ids:
                    seen_table_ids.add(tab["id"])
                    tables.append(tab)
                    asset_positions.append(
                        {
                            "asset_id": tab["id"],
                            "kind": "table",
                            "after_block": last_bid(),
                            "page": tab["page"],
                            "in_intro_pages": True,
                            "placement": "in_intro_source",
                        }
                    )
            elif lname == "para":
                for pchild in child:
                    plname = _local(pchild.tag)
                    if plname == "p":
                        segs = _parse_inline_xml(
                            pchild, bbl, label_index, nodes, counters, referenced_labels
                        )
                        if any(
                            (s["t"] == "text" and s["v"].strip()) or s["t"] == "node"
                            for s in segs
                        ):
                            blocks.append(
                                {
                                    "block_id": next_bid(),
                                    "type": "paragraph",
                                    "segments": segs,
                                    "source_spans": [
                                        {
                                            "xml_id": child.get(
                                                "{http://www.w3.org/XML/1998/namespace}id"
                                            )
                                        }
                                    ],
                                }
                            )
                    elif plname in ("itemize", "enumerate"):
                        list_group_num += 1
                        lg_id = f"lg{list_group_num}"
                        for idx, item in enumerate(pchild.findall("l:item", NS), 1):
                            item_segs: list[dict[str, Any]] = []
                            ps = item.findall(".//l:p", NS)
                            for t_el2 in ps if ps else [item]:
                                if item_segs:
                                    item_segs.append({"t": "text", "v": " "})
                                item_segs.extend(
                                    _parse_inline_xml(
                                        t_el2,
                                        bbl,
                                        label_index,
                                        nodes,
                                        counters,
                                        referenced_labels,
                                    )
                                )
                            marker = f"{idx}." if plname == "enumerate" else "-"
                            blocks.append(
                                {
                                    "block_id": next_bid(),
                                    "type": "list_item",
                                    "list_group_id": lg_id,
                                    "list_marker": marker,
                                    "segments": item_segs,
                                    "source_spans": [
                                        {
                                            "xml_id": item.get(
                                                "{http://www.w3.org/XML/1998/namespace}id"
                                            )
                                        }
                                    ],
                                }
                            )
                    elif plname in ("equation", "equationgroup"):
                        math_el = pchild.find(".//l:Math", NS)
                        tex = (
                            math_el.get("tex") if math_el is not None else ""
                        ) or _element_plain_text(pchild, bbl=bbl)
                        counters["equation"] += 1
                        eid = f"e{counters['equation']}"
                        nodes["equations"].append(
                            {
                                "id": eid,
                                "mode": "display",
                                "syntactic_role": "standalone",
                                "latex": tex.strip(),
                                "symbols": extract_math_symbols(tex),
                            }
                        )
                        blocks.append(
                            {
                                "block_id": next_bid(),
                                "type": "display_equation",
                                "segments": [
                                    {
                                        "t": "node",
                                        "ref": eid,
                                        "kind": "equation",
                                        "role": "standalone",
                                        "surface": f"$${tex.strip()}$$",
                                    }
                                ],
                                "source_spans": [
                                    {
                                        "xml_id": pchild.get(
                                            "{http://www.w3.org/XML/1998/namespace}id"
                                        )
                                    }
                                ],
                            }
                        )
                    elif plname == "figure":
                        fig = _extract_figure_asset(
                            pchild,
                            len(figures) + 1,
                            tex_dir,
                            bundle_dir,
                            bbl,
                            caption_pages,
                            "in_intro_source",
                        )
                        if fig["id"] not in seen_fig_ids:
                            seen_fig_ids.add(fig["id"])
                            figures.append(fig)
                            asset_positions.append(
                                {
                                    "asset_id": fig["id"],
                                    "kind": "figure",
                                    "after_block": last_bid(),
                                    "page": fig["page"],
                                    "in_intro_pages": True,
                                    "placement": "in_intro_source",
                                }
                            )
                    elif plname == "table":
                        tab = _extract_table_asset(
                            pchild,
                            len(tables) + 1,
                            bbl,
                            caption_pages,
                            "in_intro_source",
                        )
                        if tab["id"] not in seen_table_ids:
                            seen_table_ids.add(tab["id"])
                            tables.append(tab)
                            asset_positions.append(
                                {
                                    "asset_id": tab["id"],
                                    "kind": "table",
                                    "after_block": last_bid(),
                                    "page": tab["page"],
                                    "in_intro_pages": True,
                                    "placement": "in_intro_source",
                                }
                            )

    process_section(intro_sec, level=1)

    for lbl in sorted(referenced_labels):
        info = label_index.get(lbl)
        if not info:
            continue
        if info["kind"] == "figure":
            fid = f"fig_{info['refnum'] or len(figures) + 1}"
            if fid not in seen_fig_ids:
                fig = _extract_figure_asset(
                    info["el"],
                    len(figures) + 1,
                    tex_dir,
                    bundle_dir,
                    bbl,
                    caption_pages,
                    "referenced_by_intro",
                )
                seen_fig_ids.add(fig["id"])
                figures.append(fig)
                asset_positions.append(
                    {
                        "asset_id": fig["id"],
                        "kind": "figure",
                        "after_block": last_bid(),
                        "page": fig["page"],
                        "in_intro_pages": bool(
                            fig["page"] in metadata.get("intro_pages", [])
                        ),
                        "placement": "referenced_by_intro",
                    }
                )
        elif info["kind"] == "table":
            tid = f"table_{info['refnum'] or len(tables) + 1}"
            if tid not in seen_table_ids:
                tab = _extract_table_asset(
                    info["el"],
                    len(tables) + 1,
                    bbl,
                    caption_pages,
                    "referenced_by_intro",
                )
                seen_table_ids.add(tab["id"])
                tables.append(tab)
                asset_positions.append(
                    {
                        "asset_id": tab["id"],
                        "kind": "table",
                        "after_block": last_bid(),
                        "page": tab["page"],
                        "in_intro_pages": bool(
                            tab["page"] in metadata.get("intro_pages", [])
                        ),
                        "placement": "referenced_by_intro",
                    }
                )

    intro_pages_set = set(metadata.get("intro_pages", []))
    for key, pages in caption_pages.items():
        if not (set(pages) & intro_pages_set):
            continue
        akind, anum = key.split(":", 1)
        if akind == "table" and f"table_{anum}" not in seen_table_ids:
            for tab_el in root.findall(".//l:table", NS):
                rnum = tab_el.get("refnum")
                if rnum == anum or (not rnum and anum == "1"):
                    tab = _extract_table_asset(
                        tab_el,
                        int(anum) if anum.isdigit() else len(tables) + 1,
                        bbl,
                        caption_pages,
                        "floated_onto_intro_page",
                    )
                    seen_table_ids.add(tab["id"])
                    tables.append(tab)
                    asset_positions.append(
                        {
                            "asset_id": tab["id"],
                            "kind": "table",
                            "after_block": last_bid(),
                            "page": pages[0],
                            "in_intro_pages": True,
                            "placement": "floated_onto_intro_page",
                        }
                    )
                    break
        elif akind == "figure" and f"fig_{anum}" not in seen_fig_ids:
            for fig_el in root.findall(".//l:figure", NS):
                if fig_el.get("refnum") == anum:
                    fig = _extract_figure_asset(
                        fig_el,
                        int(anum) if anum.isdigit() else len(figures) + 1,
                        tex_dir,
                        bundle_dir,
                        bbl,
                        caption_pages,
                        "floated_onto_intro_page",
                    )
                    seen_fig_ids.add(fig["id"])
                    figures.append(fig)
                    asset_positions.append(
                        {
                            "asset_id": fig["id"],
                            "kind": "figure",
                            "after_block": last_bid(),
                            "page": pages[0],
                            "in_intro_pages": True,
                            "placement": "floated_onto_intro_page",
                        }
                    )
                    break

    content = {
        "schema_version": "bundle-v1",
        "doc_id": doc_id,
        "blocks": blocks,
        "asset_positions": asset_positions,
        "stripped_noise": [],
    }
    if pdf_path:
        from .regions import add_page_crops, add_pdf_anchors

        add_pdf_anchors(pdf_path, blocks, metadata["intro_pages"])
        add_page_crops(
            pdf_path,
            bundle_dir,
            tables,
            figures,
            asset_positions,
            metadata.get("regions", []),
            intro_pages_set,
        )
    qa = run_bundle_qa(
        content,
        nodes,
        tables,
        figures,
        baseline_words,
        mentions=metadata.get("mentions", ()),
    )
    manifest = {
        "schema_version": "bundle-v1",
        "doc_id": doc_id,
        "work_id": work_id,
        "version_role": metadata.get("version_role", "preprint"),
        "ingest_route": "latex",
        "parser_engine": subprocess.check_output(
            ["latexml", "--VERSION"], text=True, stderr=subprocess.STDOUT
        ).strip(),
        "source": {
            "kind": "arxiv_latex",
            "main_tex": str(main_tex.relative_to(tex_dir)),
            "arxiv_revision": metadata.get("arxiv_revision"),
            "pdf_sha256": metadata.get("pdf_sha256"),
        },
        "qa": qa,
    }
    write_bundle(bundle_dir, manifest, content, nodes, tables, figures)
    return manifest
