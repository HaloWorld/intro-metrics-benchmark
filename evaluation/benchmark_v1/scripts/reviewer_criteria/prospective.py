"""Build a label-free 2027 reserve from two text layers of the same October submission PDFs."""

from collections import Counter
import re
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from files import LOCAL, blind_text, checked, digest, norm, order
from editions import attach, publish, roster_row
from fetch import SOURCES

EDITION = "ICLR 2027"
REV = "b9bfffba0c81927866a747d48c6c259fb42edd76"
SIZE = 2048
HEX = re.compile(r"[a-f0-9]{64}")
STARTS = {
    "introduction",
    "introductionandmotivation",
    "introductionandoverview",
    "introductionandbackground",
    "introductionandcontributions",
}
BASIC = [
    "paper_id",
    "openreview_id",
    "pdf_sha256",
    "text_sha256",
    "text",
    "year",
    "conference",
    "title",
]


def select_rows(file, selected, columns):
    out = {}
    keep = pa.array(selected)
    for batch in file.iter_batches(batch_size=128, columns=columns):
        for row in batch.filter(
            pc.is_in(batch.column("openreview_id"), value_set=keep)
        ).to_pylist():
            k = row["openreview_id"]
            if (
                k in out
                or row["paper_id"] != k
                or row["year"] != 2027
                or row["conference"] != "iclr"
            ):
                raise ValueError("source key or edition mismatch")
            if (
                not HEX.fullmatch(row["pdf_sha256"])
                or digest(row["text"].encode()) != row["text_sha256"]
            ):
                raise ValueError("source row fingerprint mismatch")
            out[k] = row
    if set(out) != set(selected):
        raise ValueError("selected IDs missing from a pinned source layer")
    return out


def heading(line):
    a = line.strip()
    if not 2 < len(a) <= 155 or len(re.findall(r"[A-Za-z]", a)) < 4:
        return False
    canonical = norm(a) in STARTS | {
        "relatedwork",
        "relatedworks",
        "background",
        "preliminaries",
        "method",
        "methods",
        "methodology",
        "experiments",
        "results",
        "problemformulation",
        "problemsetup",
    }
    return (
        a.isupper()
        or canonical
        or (a.istitle() and len(a.split()) <= 9 and not a.endswith((".", ",", "?")))
    )


def section_opening(lines, position, title):
    # A chart rank "2 / GWPCA / 0.448" also resembles a numbered heading.
    # Demand a heading shape and ensuing paragraph or numbered subsection.
    known = {
        "background",
        "relatedwork",
        "relatedworks",
        "preliminary",
        "preliminaries",
        "methods",
        "method",
        "methodology",
        "setup",
        "motivation",
        "overview",
        "experiments",
        "notation",
        "framework",
        "model",
        "approach",
    }
    canonical = norm(title)
    if "relatedwork" in canonical or canonical.startswith("preliminar"):
        return True
    if " " not in title.strip() and canonical not in known:
        return False
    for line in lines[position + 1 : position + 22]:
        s = line.strip()
        if (
            not s
            or re.fullmatch(r"\d{3,4}", s)
            or "Under review as a conference paper" in s
        ):
            continue
        if re.fullmatch(r"2(?:\.\d+)+", s):
            return True
        if heading(s):
            continue
        if re.match(r"[-+]?\d+(?:\.\d+)?(?:\s|$)", s) and len(s.split()) < 5:
            return False
        return len(re.findall(r"[a-zA-Z]{2,}", s)) >= 4
    return False


def numbered(lines, number, stop):
    seen = set()
    for i, line in enumerate(lines[:stop]):
        s = line.strip()
        if s == str(number):
            j = i + 1
            while j < min(i + 80, len(lines)) and (
                not lines[j].strip()
                or re.fullmatch(r"\d{3,4}", lines[j].strip())
                or lines[j].strip().startswith("Under review as a conference paper at")
            ):
                j += 1
            if j >= len(lines):
                continue
            pos, title = j, lines[j].strip()
        elif m := re.fullmatch(rf"{number}\.?\s+(.+)", s):
            pos, title = i, m[1]
        else:
            continue
        if pos not in seen and heading(title):
            seen.add(pos)
            yield pos, title


def section(raw, clean, key):
    rr = raw["text"].splitlines()
    cl = clean["text"].splitlines()
    starts = [(i, t) for i, t in numbered(rr, 1, 450) if norm(t) in STARTS]
    if len(starts) != 1:
        raise ValueError("unverified numbered introduction")
    start, first = starts[0]
    pre = " ".join(rr[:start])
    if not re.search(r"anonymous (?:authors?|submission)", pre, re.I) or not re.search(
        r"(?:under review.{0,60}ICLR 2027|paper under double[- ]blind review)",
        pre,
        re.I,
    ):
        raise ValueError("unverified original anonymous submission header")
    cb = [
        i
        for i, line in enumerate(cl[:150])
        if norm(line) in {norm(first), "1" + norm(first)}
    ]
    if len(cb) != 1:
        raise ValueError("clean introduction heading not uniquely located")
    cs = cb[0]
    # Match a numbered section 2 in the raw PDF layer to the same printed heading in the cleaner layer.
    # A bare number in a plot or a page number cannot on its own establish a boundary.
    for end, title in numbered(rr, 2, min(start + 1900, len(rr))):
        if end <= start or not section_opening(rr, end, title):
            continue
        if any(
            start < i < end
            and (
                t.isupper()
                or norm(t) in {"method", "results", "experiments", "background"}
            )
            and section_opening(rr, i, t)
            for i, t in numbered(rr, 3, end)
        ):
            break
        variants = [(title, 1)]
        if end + 1 < len(rr) and heading(rr[end + 1]):
            variants.append((title + " " + rr[end + 1].strip(), 2))
        for candidate, nlines in reversed(variants):
            key_title = norm(candidate)
            for ce in range(cs + 1, min(cs + 650, len(cl))):
                options = [cl[ce]]
                if nlines == 2 and ce + 1 < len(cl):
                    options.append(cl[ce] + " " + cl[ce + 1])
                if not any(norm(s) in (key_title, "2" + key_title) for s in options):
                    continue
                body = blind_text(cl[cs + 1 : ce], clean["title"], key)
                return body, dict(
                    raw_start=[start + 1, first],
                    raw_end=[end + 1, candidate],
                    clean_start=[cs + 1, cl[cs]],
                    clean_end=[ce + 1, cl[ce]],
                )
    raise ValueError("unverified matching numbered section 2")


def build():
    clean_name = "iclr27.parquet"
    raw_name = "iclr27-direct.parquet"

    def open_source(name):
        return pq.ParquetFile(checked(LOCAL / "sources" / name, SOURCES[name][2]))

    clean = open_source(clean_name)
    raw = open_source(raw_name)
    ids = clean.read(columns=["openreview_id"]).column(0).to_pylist()
    if len(set(ids)) != len(ids) or any(not isinstance(k, str) or not k for k in ids):
        raise ValueError("incomplete or duplicate frame IDs")
    selected = sorted(ids, key=lambda k: order(EDITION, k))[:SIZE]
    clean_rows = select_rows(
        clean, selected, BASIC + ["source_text_sha256", "cleanup_version"]
    )
    raw_rows = select_rows(raw, selected, BASIC)
    roster = []
    ins = []
    for k in selected:
        c = clean_rows[k]
        r = raw_rows[k]
        if (
            c["pdf_sha256"] != r["pdf_sha256"]
            or c["source_text_sha256"] != r["text_sha256"]
            or c["title"] != r["title"]
        ):
            raise ValueError("clean and raw source layers do not identify the same PDF")
        meta = dict(
            archive_commit=REV,
            clean_text_sha256=c["text_sha256"],
            raw_text_sha256=r["text_sha256"],
            cleanup=c["cleanup_version"],
        )
        row = roster_row(EDITION, k)
        row.update(
            version_sha256=c["pdf_sha256"],
            doc_id=row["work_id"] + "@" + c["pdf_sha256"],
            locator=meta,
            source_form="pre_review_pdf_transcription",
        )
        try:
            text, anchors = section(r, c, k)
            attach(
                row,
                text,
                c["pdf_sha256"],
                "pre_review_pdf_transcription",
                dict(**meta, **anchors),
                ins,
            )
        except ValueError as exc:
            row["status"] = str(exc)
        roster.append(row)
    publish(
        EDITION,
        roster,
        ins,
        [],
        [],
        dict(
            frame="All unique IDs in the published October 2026 paper-only ICLR 2027 extraction",
            catalog_submissions=42429,
            frame_rows=len(ids),
            reserve=SIZE,
            prediction_prefix=128,
            selection="ascending SHA-256(review-intro-v1|ICLR 2027|<OpenReview ID>); take positions before input QC",
            catalog_date="2026-10-04",
            paper_snapshot_commit_time="2026-10-16T00:28:18Z",
            planned_review_release="2026-11-05",
            catalog_url=f"https://huggingface.co/datasets/woog/open-text-detector-papers/blob/{REV}/README.md",
            submission_schedule="https://iclr.cc/Conferences/2027/AuthorGuidelines",
            sources={
                n: dict(url=SOURCES[n][0], size=SOURCES[n][1], sha256=SOURCES[n][2])
                for n in [clean_name, raw_name]
            },
            raw_projection=BASIC,
            clean_projection=BASIC + ["source_text_sha256", "cleanup_version"],
            source_status=dict(Counter(r["status"] for r in roster)),
            first_128_status=dict(Counter(r["status"] for r in roster[:128])),
            use="Two matching text layers of the same anonymous submitted PDF; identification and boundaries checked on the raw layer. No decisions or reviews read.",
        ),
    )


if __name__ == "__main__":
    build()
