"""Extract the registered prose spans; keep a pointer to the source line of every character."""

from bisect import bisect_right
import csv
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import unicodedata


ROOT = Path(__file__).resolve().parents[1]


def json_file(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pdftotext():
    bundled = (Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies"
               / "native/poppler/poppler/bin/pdftotext")
    return os.environ.get("PDFTOTEXT") or shutil.which("pdftotext") or str(bundled)


def sections():
    with (ROOT / "data/calibration-sections.tsv").open(encoding="utf-8", newline="") as stream:
        return {r["id"]: r for r in csv.DictReader(stream, delimiter="\t")}


def ranges(spec):
    for entry in spec.split(";"):
        page, intervals = entry.split(":")
        for interval in intervals.split(","):
            low, high = map(int, interval.split("-"))
            yield int(page), low, high


def source_pages(paper, section, archive):
    paper_id = paper["id"]
    mode = section["format"]
    if mode == "archive":
        source = ROOT / "local/archive" / f"{paper_id}.txt"
        content = source.read_bytes()
        if sha(content) != archive[paper_id]["text_sha256"]:
            raise ValueError("archived text has changed")
        text = content.decode("utf-8")
    else:
        source = ROOT / "local/pdfs" / f"{paper_id}.pdf"
        if sha(source.read_bytes()) != paper["pdf_sha256"]:
            raise ValueError("PDF differs from the historical version")
        last_page = max(p for p, _, _ in ranges(section["page_lines"]))
        text = subprocess.check_output([
            pdftotext(), "-" + mode, "-enc", "UTF-8", "-eol", "unix", "-f", "1",
            "-l", str(last_page), str(source), "-",
        ]).decode("utf-8")
    return [[line.strip() for line in page.split("\n") if line.strip()] for page in text.split("\f")]


@dataclass
class Passage:
    text: str
    offsets: list
    locations: list

    def location(self, start, end):
        first = self.locations[bisect_right(self.offsets, start) - 1]
        last = self.locations[bisect_right(self.offsets, end - 1) - 1]
        return f"p{first[0]}:L{first[1]}–p{last[0]}:L{last[1]}"


def join_lines(lines):
    # Preserve common compound-word hyphens and remove discretionary line-break hyphens.
    # All locations still point to the unnormalized source lines.
    parts, offsets, locations = [], [], []
    length = 0
    for page, line, raw in lines:
        value = " ".join(unicodedata.normalize("NFKC", raw).split())
        if not value:
            continue
        joiner = " " if parts else ""
        if parts and parts[-1].endswith(("-", "\u00ad")) and value[0].islower():
            previous = re.search(r"[\w-]+-$", parts[-1])
            prefix = previous.group()[:-1].lower() if previous else ""
            if "-" not in prefix and prefix not in {
                "state", "of", "the", "non", "cross", "multi", "pre", "self", "two", "long", "low",
                "high", "fine", "real", "end", "in", "spatio", "problem", "time", "post",
            }:
                parts[-1] = parts[-1][:-1]
                length -= 1
            joiner = ""
        offsets.append(length + len(joiner))
        locations.append((page, line))
        parts.extend([joiner, value])
        length += len(joiner) + len(value)
    return Passage("".join(parts), offsets, locations)


def extract(paper, section, archive):
    pages = source_pages(paper, section, archive)
    lines = []
    for page, low, high in ranges(section["page_lines"]):
        if page > len(pages) or not 1 <= low <= high <= len(pages[page - 1]):
            raise ValueError(f"invalid registered span on page {page}; check extractor version")
        for i in range(low, high + 1):
            lines.append((page, i, pages[page - 1][i - 1]))
    return join_lines(lines)
