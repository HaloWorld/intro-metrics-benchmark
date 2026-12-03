"""Recover captions, panel groups and printed word boundaries from a PDF edition."""

from collections import defaultdict
from dataclasses import dataclass
import re

import pymupdf


NUMBERED_CAPTION = re.compile(
    r"^(?P<kind>(?i:fig(?:ure)?\.?|table))\s+(?P<number>\d+|[IVXLCDM]+)\s*[:.](?=\s|$)"
)
PANEL_LABEL = re.compile(r"^\(([a-z])\)(?=\s|$)")


@dataclass(frozen=True)
class LayoutItem:
    label: str
    box: tuple
    text: str
    caption: str = ""


def same_column(left, right):
    overlap = min(left[2], right[2]) - max(left[0], right[0])
    return overlap > 0 and overlap >= 0.5 * min(left[2] - left[0], right[2] - right[0])


def adjacent_panel_label(text, box, items):
    if not PANEL_LABEL.match(text):
        return False
    for item in items:
        if item.label != "picture" or not same_column(box, item.box):
            continue
        gap = box[1] - item.box[3]
        if -3 <= gap <= 25 and not any(
            other.box[1] >= item.box[3] - 1
            and other.box[3] <= box[1] + 1
            and same_column(box, other.box)
            and NUMBERED_CAPTION.match(other.text)
            for other in items
        ):
            return True
    return False


def panel_regions(page, items):
    """Walk from a numbered figure caption through contiguous pictures and panel labels."""
    groups = []
    for main in items:
        title = NUMBERED_CAPTION.match(main.text)
        if not title or title["kind"].lower() == "table":
            continue
        key = title["number"]
        above = sorted(
            (
                item
                for item in items
                if item.box[3] <= main.box[1] + 3 and same_column(item.box, main.box)
            ),
            key=lambda item: (-item.box[3], item.box[0]),
        )
        members = [main]
        pictures = []
        panels = []
        top = main.box[1]
        for item in above:
            if top - item.box[3] > 40 or NUMBERED_CAPTION.match(item.text):
                break
            if item.label == "picture":
                other_caption = NUMBERED_CAPTION.match(item.caption)
                if other_caption and (
                    other_caption["kind"].lower() == "table"
                    or other_caption["number"] != key
                ):
                    break
                pictures.append(item)
            elif PANEL_LABEL.match(item.text) and item.label in {"text", "caption"}:
                panels.append(item)
            elif item.label != "caption":
                break
            members.append(item)
            top = min(top, item.box[1])
        if len(pictures) < 2:
            continue
        panel_letters = set(re.findall(r"\(([a-z])\)", main.text))
        panel_letters.update(PANEL_LABEL.match(i.text)[1] for i in panels)
        linked = sum(main.text == i.caption for i in pictures)
        if len(panel_letters) < 2 and linked < 2:
            continue
        boxes = [m.box for m in members]
        groups.append(
            dict(
                id="fig_" + key,
                kind="figure",
                page=page,
                origin="docling_caption_cluster",
                bbox=[
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                ],
                caption=main.text,
                caption_bbox=list(main.box),
                subcaptions=[
                    i.text for i in sorted(panels, key=lambda i: (i.box[1], i.box[0]))
                ],
                component_bboxes=[
                    list(i.box)
                    for i in sorted(pictures, key=lambda i: (i.box[1], i.box[0]))
                ],
            )
        )
    return groups


def wrapped_compounds(path, pages):
    """Only restore a split term when the same edition also prints it hyphenated on one line."""
    by_page = defaultdict(list)
    with pymupdf.open(path) as document:
        for page_no in sorted(pages):
            for block in document[page_no - 1].get_text(
                "dict", flags=pymupdf.TEXTFLAGS_TEXT
            )["blocks"]:
                lines = block.get("lines", [])
                for first, second in zip(lines, lines[1:]):
                    left = "".join(s["text"] for s in first["spans"]).rstrip()
                    right = "".join(s["text"] for s in second["spans"]).lstrip()
                    prefix = re.search(r"\b([A-Za-z]+)-$", left)
                    suffix = re.match(r"([A-Za-z]+)\b", right)
                    if prefix and suffix:
                        word = prefix[1] + "-" + suffix[1]
                        by_page[page_no].append((first["bbox"], word))
        if not by_page:
            return {}
        printed = {
            word.casefold()
            for page in document
            for word in re.findall(r"\b[A-Za-z]+-[A-Za-z]+\b", page.get_text())
        }
    return {
        page: [(box, word) for box, word in entries if word.casefold() in printed]
        for page, entries in by_page.items()
    }


def restore_compounds(text, box, candidates):
    for line, word in candidates:
        middle = (line[1] + line[3]) / 2
        if box[1] - 1 <= middle <= box[3] + 1 and same_column(box, line):
            text = re.sub(r"\b" + re.escape(word.replace("-", "")) + r"\b", word, text)
    return text
