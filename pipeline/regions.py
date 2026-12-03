"""Match reviewed PDF rectangles to the same edition and keep the native extraction evidence."""

from pathlib import Path
import re

from .models import clean_ws, sha256_bytes, render_table_markdown
from .sources import DATA, read


def reviewed_boxes(spec):
    data = read(DATA / "pilot/page-regions.json").get(spec["doc_id"])
    if data and data["pdf_sha256"] == spec.get("source_sha256"):
        return data["regions"]
    return []


def within_region(page, box, regions):
    if not box:
        return None
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return next(
        (
            r
            for r in regions
            if r["page"] == page
            and r["bbox"][0] <= x <= r["bbox"][2]
            and r["bbox"][1] <= y <= r["bbox"][3]
        ),
        None,
    )


def read_reference_column(page, region, asset):
    """Reconcile a reviewed references-only column with the edition's printed words."""
    import pymupdf

    spec = region["printed_reference_column"]
    box = pymupdf.Rect(spec["bbox"])
    col = spec["column"]
    rows = asset.get("rows", [])
    if not rows or any(len(row) <= col for row in rows):
        return
    lines = []
    for word in sorted(
        page.get_text("words", clip=box), key=lambda w: (round(w[1], 1), w[0])
    ):
        if not re.fullmatch(r"\[\d+\],?", word[4]):
            return
        if not lines or abs(lines[-1][0][1] - word[1]) > 3:
            lines.append([])
        lines[-1].append(word)
    if len(lines) != len(rows):
        return
    changes = []
    for i, (row, words) in enumerate(zip(rows, lines)):
        words.sort(key=lambda w: w[0])
        printed = " ".join(w[4] for w in words)
        if not re.fullmatch(r"[\s\d,;\[\]]+", row[col]):
            continue
        old = row[col]
        if old == printed:
            continue
        ids = set(re.findall(r"\d+", printed))
        if not set(re.findall(r"\d+", old)) <= ids:
            continue
        y0 = min(w[1] for w in words) - 4
        y1 = max(w[3] for w in words) + 4
        other = page.get_text(
            "text", clip=pymupdf.Rect(region["bbox"][0], y0, box.x0, y1)
        )
        displaced = ids - set(re.findall(r"\d+", old))
        change = dict(
            row=i,
            column=col,
            original=old,
            printed=printed,
            source_bbox=[box.x0, y0, box.x1, y1],
        )
        if displaced and col > 0:
            before = row[col - 1]
            cleaned = before
            for number in sorted(displaced):
                if "[" + number + "]" not in other:
                    cleaned = re.sub(r"\[" + number + r"\],?\s*", "", cleaned)
            if cleaned != before:
                change.update(adjacent_column=col - 1, adjacent_original=before)
                row[col - 1] = cleaned.strip()
        row[col] = printed
        changes.append(change)
    if changes:
        asset["printed_cell_corrections"] = changes
        asset["markdown"] = render_table_markdown(asset["headers"], rows)


def add_page_crops(
    pdf_path,
    directory,
    tables,
    figures,
    positions,
    regions,
    intro_pages,
    *,
    correct_pdf_cells=False,
):
    import pymupdf

    with pymupdf.open(pdf_path) as doc:
        for r in regions:
            page = doc[r["page"] - 1]
            kind, aid = r["kind"], r["id"]
            records = figures if kind == "figure" else tables
            asset = next((a for a in records if a["id"] == aid), None)
            if asset is None:
                caption = (
                    r.get("caption")
                    or clean_ws(
                        page.get_text("text", clip=pymupdf.Rect(r["caption_bbox"]))
                    ).strip()
                )
                asset = dict(
                    id=aid,
                    number=aid.split("_", 1)[1],
                    caption=caption,
                    placement=r["placement"],
                    extraction="panel_group"
                    if r.get("origin") == "docling_caption_cluster"
                    else "reviewed_crop_only",
                )
                if kind == "table":
                    asset.update(headers=[], rows=[], markdown="")
                else:
                    asset["subcaptions"] = []
                records.append(asset)
            if (
                correct_pdf_cells
                and kind == "table"
                and r.get("printed_reference_column")
            ):
                read_reference_column(page, r, asset)
            path = Path(kind + "s") / (aid + ".png")
            (directory / path).parent.mkdir(exist_ok=True, parents=True)
            page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2), clip=pymupdf.Rect(r["bbox"]), alpha=False
            ).save(directory / path)
            asset.update(
                page=r["page"],
                bbox=r["bbox"],
                coord_origin="top-left",
                png_relpath=path.as_posix(),
                png_sha256=sha256_bytes((directory / path).read_bytes()),
                origin=r.get("origin", "reviewed_same_version_pdf_crop"),
            )
            if r.get("component_bboxes"):
                asset.update(
                    component_bboxes=r["component_bboxes"], subcaptions=r["subcaptions"]
                )
            pos = next((p for p in positions if p["asset_id"] == aid), None)
            if pos is None:
                pos = dict(
                    asset_id=aid, kind=kind, after_block=None, placement=r["placement"]
                )
                positions.append(pos)
            pos.update(page=r["page"], in_intro_pages=r["page"] in intro_pages)


def add_pdf_anchors(pdf_path, blocks, pages):
    """Join unique prose fragments to physical pages while retaining the XML locator."""
    import pymupdf

    with pymupdf.open(pdf_path) as doc:
        for block in blocks:
            fragments = [s["v"] for s in block["segments"] if s["t"] == "text"]
            candidates = []
            for fragment in fragments:
                words = re.findall(r"[A-Za-z]+", fragment)
                if len(words) >= 4:
                    candidates.extend((" ".join(words[:5]), " ".join(words[-5:])))
            for phrase in dict.fromkeys(candidates):
                matches = [
                    (p, box) for p in pages for box in doc[p - 1].search_for(phrase)
                ]
                if len(matches) == 1:
                    page, box = matches[0]
                    block["source_spans"].append(
                        dict(
                            page=page,
                            bbox=[round(x, 2) for x in box],
                            coord_origin="top-left",
                            matched_text=phrase,
                        )
                    )
                    break
