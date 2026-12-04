"""Read registered manuscript bodies and retrieve cited or term-matched passages offline."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import math
from pathlib import Path
import re
import unicodedata

from . import fullpaper_protocol as protocol, sources

NUMBER = r"(?:\d+(?:\.\d+)*|[IVXLCDM]+)"
PREFIX = re.compile(rf"^({NUMBER})[.)]?\s+(\S.*)$")
CAPTION = re.compile(rf"^(fig(?:ure)?\.?|table)\s*({NUMBER})\s*(?:[.:—–-]|$)", re.I)
REF = re.compile(rf"\b(sec(?:tion)?|fig(?:ure)?|table)\.?\s+({NUMBER})\b", re.I)
STOP = set(
    "a an and are as at be by can for from has have in is it of on or our that the their these this to we which with".split()
)
BOILER = re.compile(
    r"under review as a (?:conference|journal) paper|published as a conference paper|"
    r"authorized licensed use limited to|downloaded on .* from ieee|"
    r"^arxiv:\s*\d|copyright ©|^©\s*\d{4}|^anonymous (?:authors?|submission)\b",
    re.I,
)
# PDF text layers sometimes splice a byline or publication footer into a prose sentence.
ORCID = re.compile(
    r"(?:\b[a-z]\s+(?=https?://))?(?:(?:https?://(?:www\.)?orcid\.org/)|"
    r"(?:\bORCID(?:\s+iD)?\s*:?\s*))?\b\d{4}-\d{4}-\d{4}-[\dX]{4}\b",
    re.I,
)
EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b")
PUBLICATION = re.compile(
    r"\b(?:e[ -]?mail\s*:|orcid\.org|is with (?:the )?[^,.;]{0,85}(?:university|institute|department)|"
    r"proceedings published by|\d{4} (?:IEEE|ACM) international conference|"
    r"\d+\s+proceedings of the|et al\s*\.:\s+[A-Z]|this is an open access article|"
    r"creative commons attribution licen[cs]e|CC[- ]BY [\d.]|copyright holder for this preprint|"
    r"this version posted|licen[cs]e to display the preprint|this work is licensed|"
    r"permission to make digital|acm reference format)",
    re.I,
)
ACK_TAIL = re.compile(
    r"\backnowledg(?:e)?ments?\s*(?=[:.]|\s+(?:the authors|we thank|the work|this work))", re.I
)


def without_metadata(text):
    if match := ACK_TAIL.search(text):
        text = text[: match.start()].rstrip()
    if ORCID.search(text):
        if re.search(r"\b(?:university|institute|department|school of)\b", text, re.I):
            return ""
        # Keep the sentence on both sides of a run of clearly delimited footnote IDs.
        text = re.sub(r"(\w)-\s{2,}(?=[a-z])", r"\1", ORCID.sub("", text))
        text = " ".join(text.split())
    if PUBLICATION.search(text) or EMAIL.search(text):
        return ""
    return text


def safe_chunks(chunks):
    result = []
    for chunk in chunks:
        text = without_metadata(chunk["text"])
        if text:
            result.append(
                {**chunk, "text": text, "section": without_metadata(chunk["section"]) or "Body"}
            )
    if not result:
        raise ValueError("NO_CLEAN_BODY_EVIDENCE")
    return result


def normalized(text):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", text).casefold())


@dataclass(frozen=True)
class Source:
    path: Path
    kind: str
    sha: str
    next_heading: str
    first_page: int = 0
    intro_heading: str = ""


@lru_cache(maxsize=2)
def roster(cohort):
    if cohort == "historical400":
        work = sources.LOCAL / "historical400/work"
        paths = {}
        for r in sources.rows(sources.LOCAL / "historical400/results/manuscripts.jsonl"):
            key, kind = r["forum_id"], r["kind"]
            if not re.fullmatch(r"[\w-]+", key):
                raise ValueError("invalid historical ID")
            if kind == "Re2_deadline_manuscript":
                src = Source(
                    work / "re2" / f"{key}.md",
                    "md",
                    r["sha256"],
                    r["next"],
                    intro_heading=r["start"],
                )
            elif kind == "ICLR23_blind_record_Oct26":
                src = Source(work / "fed-pdf-120.json", "fed", r["sha256"], r["next"])
            elif kind in {
                "ICLR24_identical_early_attachment",
                "ICLR2024_verified_submission_pdf",
                "ICLR2025_verified_submission_pdf",
            }:
                sub = "earlypdf25" if r["year"] == 2025 else "earlypdf"
                src = Source(work / sub / f"{key}.pdf", "pdf", r["binary_sha256"], r["next"])
            else:
                raise ValueError("unregistered submission route")
            paths[key] = src
        expected = 132
    elif cohort == "dev":
        paths = {}
        for r in sources.rows(sources.DATA / "benchmark/dev.jsonl"):
            key = r["id"]
            if r["split"] != "dev" or not re.fullmatch(r"[ABCO]\d{2}-20\d{2}", key):
                raise ValueError("invalid dev roster")
            paths[key] = Source(
                sources.LOCAL / "seed120/pdfs" / f"{key}.pdf",
                "pdf",
                r["source"]["sha256"],
                r["next_heading"],
                r["intro_pages"][-1],
            )
        expected = 120
    else:
        raise ValueError("unregistered manuscript cohort")
    if len(paths) != expected:
        raise ValueError("incomplete manuscript roster")
    return paths


@lru_cache(maxsize=1)
def fed_texts(path):
    return sources.read(path)


def pdf_lines(path):
    import pymupdf

    with pymupdf.open(path) as doc:
        pages = [p.get_text("text").splitlines() for p in doc]
    # Remove recurring running titles/author lists at page edges. Retain numbered headings.
    edges = Counter()
    for lines in pages:
        edges.update({s.strip() for s in lines[:3] + lines[-3:] if len(s.strip()) > 12})
    result = []
    for pg, lines in enumerate(pages, 1):
        for i, line in enumerate(lines):
            s = line.strip()
            if (
                (i < 3 or i >= len(lines) - 3)
                and edges[s] >= 2
                and not PREFIX.match(s)
                and not s.isupper()
            ):
                continue
            result.append((pg, i + 1, s))
    return result


def clean_line(text):
    text = unicodedata.normalize("NFKC", text.strip())
    return "" if BOILER.search(text) else text


def title_text(text):
    return re.sub(r"^\s*#+\s*", "", text).strip().strip("*").strip()


def looks_title(text):
    return bool(
        text
        and len(text) < 125
        and len(text.split()) <= 16
        and re.search(r"[A-Za-z]", text)
        and not re.search(r"[,;.!?]\s*$", text)
    )


def body_start(lines, src):
    expected = normalized(src.next_heading)
    for i, (page, _, text) in enumerate(lines):
        if page < src.first_page or not text:
            continue
        # PDF small caps and section numbers sometimes occupy separate physical lines.
        if normalized(text) == expected:
            if re.fullmatch(NUMBER, title_text(text).rstrip("."), re.I):
                if (
                    i + 1 >= len(lines)
                    or lines[i + 1][0] != page
                    or not looks_title(lines[i + 1][2])
                ):
                    continue
            return i
        if not normalized(text) or not expected.startswith(normalized(text)):
            continue
        combined = text
        for j in range(i + 1, min(i + 5, len(lines))):
            if lines[j][0] != page:
                break
            combined += lines[j][2]
            if normalized(combined) == expected:
                return i
    raise ValueError("registered post-introduction heading missing")


def bibliography(text):
    bare = re.sub(rf"^(?:{NUMBER})[.)]?\s+", "", title_text(text), flags=re.I)
    return normalized(bare) in {"references", "bibliography", "literaturecited", "workscited"}


def heading(text):
    bare = title_text(text)
    if text.startswith("#") or (PREFIX.match(bare) and looks_title(bare)):
        return bare
    if normalized(bare) in {
        "limitations",
        "discussion",
        "conclusion",
        "conclusions",
        "acknowledgments",
        "acknowledgements",
    }:
        return bare
    return None


def section_kind(section):
    name = normalized(section)
    for term in ("limitation", "discussion", "conclusion", "acknowledg"):
        if term in name:
            return term
    return "body"


def chunks_from_lines(raw, src):
    lines = [(p, n, clean_line(s)) for p, n, s in raw]
    start = body_start(lines, src)
    if src.kind == "md" and src.intro_heading:
        from .route_markdown import checked_intro_lines

        intro = next(
            i for i, (_, _, s) in enumerate(lines) if normalized(s) == normalized(src.intro_heading)
        )
        clipped, earlier = checked_intro_lines([s for _, _, s in lines[intro:start]])
        if earlier:
            start = intro + len(clipped)
            if normalized(lines[start][2]) != normalized(earlier):
                start -= 1  # The true body heading was glued to the last introduction line.
            p, n, _ = lines[start]
            lines[start] = (p, n, earlier)
    end = next((i for i in range(start + 1, len(lines)) if bibliography(lines[i][2])), None)
    if end is None:
        raise ValueError("reference boundary missing in registered manuscript")
    lines = lines[start:end]
    chunks = []
    section = title_text(src.next_heading)
    pending = []

    def add(kind, tokens, target=""):
        if not tokens:
            return
        first, last = tokens[0][1:], tokens[-1][1:]
        loc = f"p{first[0]}–{last[0]}" if first[0] else f"L{first[1]}–{last[1]}"
        chunks.append(
            dict(
                chunk_id=f"c{len(chunks) + 1:03}",
                section=section,
                page_or_lines=loc,
                kind=kind,
                target=target,
                text=" ".join(t[0] for t in tokens),
            )
        )

    def flush():
        size = protocol.WINDOW_WORDS
        for off in range(0, len(pending), size - protocol.OVERLAP_WORDS):
            add(section_kind(section), pending[off : off + size])
            if off + size >= len(pending):
                break
        pending.clear()

    i = 0
    while i < len(lines):
        page, number, text = lines[i]
        i += 1
        if not text:
            continue
        # Separate PDF glyph runs for '3' and 'METHOD' form one heading.
        if (
            re.fullmatch(NUMBER + r"[.)]?", text)
            and i < len(lines)
            and lines[i][0] == page
            and looks_title(lines[i][2])
            and (lines[i][2][0].isupper() or i == 1)
        ):
            text = text + " " + lines[i][2]
            i += 1
        new = heading(text)
        if new or i == 1:
            flush()
            section = new or title_text(text)
            continue
        if section_kind(section) == "acknowledg" or re.fullmatch(r"\d{3}", text):
            continue
        words = [(w, page, number) for w in text.split()]
        pending.extend(words)
        cap = CAPTION.match(text.lstrip("*"))
        if cap:
            capture = words.copy()
            # Captions in PDF text layers wrap across lines, often above a table of values.
            for p, n, extra in lines[i : i + 6]:
                if p != page or not extra or heading(extra) or CAPTION.match(extra):
                    break
                if len(capture) >= 12 and capture[-1][0].endswith("."):
                    break
                capture.extend((w, p, n) for w in extra.split())
            typ = "figure" if cap[1].lower().startswith("fig") else "table"
            add("caption", capture[:130], f"{typ}:{cap[2].lower()}")
    flush()
    if not chunks:
        raise ValueError("empty post-introduction body")
    return chunks


def read_body(cohort, key):
    src = roster(cohort).get(key)
    if src is None:
        raise ValueError("manuscript outside the registered cohort")
    if src.kind == "fed":
        text = fed_texts(src.path)[key]["text"]
        if hashlib.sha256(text.encode("utf-8", "replace")).hexdigest() != src.sha:
            raise ValueError("archived manuscript checksum differs")
    else:
        sources.check_source(src.path, src.sha)
        if src.kind == "pdf":
            return chunks_from_lines(pdf_lines(src.path), src)
        text = src.path.read_text()
    return chunks_from_lines([(0, n, s) for n, s in enumerate(text.splitlines(), 1)], src)


def terms(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.casefold()) if len(w) > 1 and w not in STOP]


def reference_keys(text):
    kinds = {"sec": "section", "fig": "figure", "tab": "table"}
    return list(
        dict.fromkeys(f"{kinds[m[1][:3].lower()]}:{m[2].lower()}" for m in REF.finditer(text))
    )


class BodyIndex:
    def __init__(self, chunks):
        self.chunks = chunks
        self.postings = defaultdict(list)
        self.targets = defaultdict(list)
        self.lengths = []
        for i, c in enumerate(chunks):
            counts = Counter(terms(c["section"] + " " + c["text"]))
            self.lengths.append(counts.total())
            for word, freq in counts.items():
                self.postings[word].append((i, freq))
            if c["target"]:
                self.targets[c["target"]].append(i)
            if m := PREFIX.match(c["section"]):
                parts = m[1].lower().split(".")
                for depth in range(1, len(parts) + 1):
                    self.targets["section:" + ".".join(parts[:depth])].append(i)
        self.average = sum(self.lengths) / max(1, len(chunks)) or 1

    def retrieve(self, query, crossrefs=(), keywords=()):
        scores = [0.0] * len(self.chunks)
        k1, b = protocol.BM25_K1, protocol.BM25_B
        for word in sorted(set(terms(" ".join([query, *keywords])))):
            hits = self.postings.get(word, ())
            idf = math.log1p((len(scores) - len(hits) + 0.5) / (len(hits) + 0.5))
            for i, freq in hits:
                scores[i] += (
                    idf
                    * freq
                    * (k1 + 1)
                    / (freq + k1 * (1 - b + b * self.lengths[i] / self.average))
                )
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
        selected = []
        for key in dict.fromkeys([*crossrefs, *reference_keys(query)]):
            matches = self.targets.get(key)
            if matches:
                selected.append(max(matches, key=lambda i: (scores[i], -i)))
        picks = list(dict.fromkeys([*selected, *order]))[: protocol.TOP_BLOCKS]
        return [self.chunks[i] for i in picks]
