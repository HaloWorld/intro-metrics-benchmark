"""Resolve registered versions without changing a paper's source or evaluation split."""

from contextlib import contextmanager
import hashlib
import json
import re
import tarfile
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
import shutil

from scripts import corpus as historical

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LOCAL = ROOT / "local"
PILOT = (
    "A07-2023",
    "A01-2025",
    "A01-2024",
    "A01-2023",
    "A08-2025",
    "I022",
    "I035",
    "I086",
    "cCFqcrq0d8",
)
DUAL = {"A07-2023", "A01-2025"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_source(path, expected):
    if not re.fullmatch(r"[0-9a-f]{64}", expected or "") or digest(path) != expected:
        raise ValueError(
            f"{path.name}: source checksum differs from the registered version"
        )


def unpack_source(archive, destination):
    with tarfile.open(archive) as tar:
        tar.extractall(destination, filter="data")


def tex_archive(revision, cache, fetch):
    if not re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})v[1-9]\d*", revision):
        raise ValueError("an exact arXiv revision is required")
    path = cache / (revision.replace("/", "_") + ".tar.gz")
    url = "https://arxiv.org/src/" + revision
    if not path.exists() and fetch:
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            archive = Path(tmp) / "source"
            with (
                urlopen(
                    Request(url, headers={"User-Agent": "IntroMetricsResearch/1.0"}),
                    timeout=90,
                ) as response,
                archive.open("wb") as output,
            ):
                shutil.copyfileobj(response, output)
            if not tarfile.is_tarfile(archive):
                raise ValueError("this revision did not return a source archive")
            archive.replace(path)
    return path, url


def benchmark(row):
    key = row["id"]
    s = row["source"]
    w = {
        k: row[k]
        for k in ("title", "authors", "year", "venue", "venue_series", "area", "rank")
    }
    w.update(
        work_id="work:" + row["dblp_key"],
        external_ids={
            "dblp_key": row["dblp_key"],
            "doi": row["doi"],
            "arxiv": s["arxiv_revision"].split("v")[0]
            if s.get("arxiv_revision")
            else None,
        },
    )
    role = {"author_preprint": "preprint", "published": "published"}.get(
        s["version"], "unspecified"
    )
    revision = s.get("arxiv_revision")
    if (
        role == "unspecified"
        and s["version"] == "author_or_institutional_copy"
        and revision
        and s.get("version_url") == f"https://arxiv.org/pdf/{revision}"
    ):
        role = "preprint"
    return dict(
        doc_id=key,
        work=w,
        kind="pdf_layout",
        path=LOCAL / "benchmark-pdfs" / (key + ".pdf"),
        source_sha256=s["sha256"],
        url=s.get("version_url", s["url"]),
        source_role=s["version"],
        version_role=role,
        arxiv_revision=revision if role == "preprint" else None,
        intro_pages=row["intro_pages"],
        heading=row["heading"],
        next_heading=row["next_heading"],
        caption_pages=row["caption_pages"],
        mentions=row["figure_table_mentions"],
        split="stratified_" + row["split"],
        baseline_words=len((DATA / "benchmark" / row["txt"]).read_text().split()),
    )


def historical_version_role(row):
    if row.get("version_role"):
        return row["version_role"]
    location = urlsplit(row["pdf_url"])
    path = location.path.lower()
    proceedings = location.hostname in {"proceedings.neurips.cc", "proceedings.iclr.cc"}
    if proceedings and path.endswith(("-paper.pdf", "-paper-conference.pdf")):
        return "published"
    if (
        location.hostname == "link.springer.com"
        and path.startswith("/content/pdf/10.")
        and path.endswith(".pdf")
    ):
        return "published"
    return "unspecified"


OPENREVIEW_SERIES = {"ICLR": "conf/iclr", "NeurIPS": "conf/nips", "ICML": "conf/icml"}


def historical_spec(row, sections, recovery, stats):
    key = row["id"]
    archive = recovery["text_archive"]["papers"].get(key)
    section = sections.get(key)
    bounds = row.get("boundary", "")
    start, _, end = bounds.partition("→")
    start = re.sub(r".*?(?:;\s*|:\s*)(?=[\w. ]*intro)", "", start, flags=re.I).strip()
    heading = re.search(r"(?:\b[1I]\.?\s+)?Introduction", start, re.I)
    next_heading = re.sub(r"\s*(?:\(|;|→).*", "", end).removeprefix(" before ").strip()
    if section:
        pages = sorted({p for p, _, _ in historical.ranges(section["page_lines"])})
    elif row.get("intro_start_page") and row.get("next_heading_page"):
        pages = list(range(row["intro_start_page"], row["next_heading_page"] + 1))
    else:
        match = re.search(
            r"PDF\s+(?:pp?\.|pages?)\s*(\d+)(?:\s*[-–—]\s*(\d+))?", bounds, re.I
        )
        pages = (
            list(range(int(match[1]), int(match[2] or match[1]) + 1)) if match else []
        )
    work = dict(
        work_id="work:historical/" + key,
        title=row["title"],
        authors=[],
        year=row["year"],
        venue=None,
        venue_series=None,
        rank=None,
        area=None,
        external_ids={"historical_id": key, "source_page": row["source_page"]},
    )
    return dict(
        doc_id=key,
        work=work,
        kind="plaintext" if archive else "pdf_layout",
        path=LOCAL
        / ("archive" if archive else "pdfs")
        / (key + (".txt" if archive else ".pdf")),
        source_sha256=archive["text_sha256"] if archive else row["pdf_sha256"],
        pdf_sha256=row["pdf_sha256"],
        url=row["pdf_url"],
        archive_source=recovery["text_archive"].get("dataset") if archive else None,
        version_role=historical_version_role(row),
        intro_pages=pages,
        heading=heading.group() if heading else "Introduction",
        next_heading=next_heading or row.get("next_heading"),
        registered_lines=section and section["page_lines"],
        split="historical_" + row["group"],
        baseline_words=stats.get(key),
    )


def markdown_spec():
    m = read(DATA / "pilot/markdown-source.json")
    key = m["forum_id"]
    return dict(
        doc_id=key,
        work=dict(
            work_id="work:openreview/" + key,
            title=m["title"],
            authors=[],
            year=m["year"],
            venue=m["venue"],
            venue_series=OPENREVIEW_SERIES.get(m["venue"]),
            area=None,
            rank=None,
            external_ids={"openreview_forum": key},
        ),
        path=DATA / "pilot" / (key + ".md"),
        source_sha256=m["excerpt_sha256"],
        kind="markdown",
        version_role="submitted",
        url=m["archive_url"],
        heading=m["start"],
        next_heading=m["next"],
        split="reviewer_grounded",
        source_extra={
            "archive_member": m["member"],
            "manuscript_sha256": m["sha256"],
            "source_first_line": m["source_first_line"],
        },
    )


def review_archive(ids, group, collect):
    directory = LOCAL / "historical400"
    inventory = directory / "results/manuscripts.jsonl"
    if not inventory.is_file():
        if group in {"historical400", "reviewer-grounded"}:
            raise ValueError(
                "the version-verified historical400 source archive is required"
            )
        return
    verified = set(read(DATA / "pilot/reviewer-ids.json"))
    reviews = {
        r["forum_id"]: r for r in rows(directory / "results/verified-pairs.jsonl")
    }
    proofs = {}
    for row in rows(inventory):
        key = row["forum_id"]
        if not (
            key in ids
            or group == "historical400"
            or group == "reviewer-grounded"
            and key in verified
        ):
            continue
        collect(key, archived_spec, row, directory, verified, reviews, proofs)


def archived_spec(row, directory, verified, reviews, proofs):
    key = row["forum_id"]
    w = dict(
        work_id="work:openreview/" + key,
        title=row["title"],
        year=row["year"],
        authors=[],
        venue=row["venue"],
        venue_series=OPENREVIEW_SERIES.get(row["venue"]),
        area=None,
        rank=None,
        external_ids={"openreview_forum": key},
    )
    spec = dict(
        doc_id=key,
        source_sha256=row["sha256"],
        version_role="submitted",
        url=row["archive_url"],
        heading=row["start"].strip(),
        next_heading=row["next"].strip(),
        source_extra={"archive_member": row["member"]},
        split="reviewer_grounded" if key in verified else "historical400",
        work=w,
    )
    if key in reviews:
        r = reviews[key]
        spec["peer_review"] = dict(
            quote=r["introduction"]["excerpt"],
            review={
                k: r["review"][k]
                for k in (
                    "note_id",
                    "url",
                    "field",
                    "field_sha256",
                    "start",
                    "end",
                    "excerpt",
                )
            },
        )
    if row["kind"] == "Re2_deadline_manuscript":
        spec.update(kind="markdown", path=directory / "work/re2" / (key + ".md"))
        return spec
    year = row["year"]
    fed = row["kind"] == "ICLR23_blind_record_Oct26"
    filename = "orig-fed.json" if fed else "orig-" + str(year)[-2:] + ".json"
    archive = directory / "work" / filename
    if archive not in proofs:
        proofs[archive] = read(archive)
    segments = proofs[archive][key]["segments"]
    if fed:
        spec.update(
            kind="plaintext",
            path=directory / "work/fed-pdf-120.json",
            archive_text_member=key,
        )
    else:
        path = (
            directory
            / "work"
            / ("earlypdf25" if year == 2025 else "earlypdf")
            / (key + ".pdf")
        )
        # Most 2024 evidence uses archived full text. A matching fixed PDF is
        # also available; its independent checksum identifies the binary input.
        pages = sorted({b["page"] for b in segments if b.get("page")})
        if not pages:
            source = directory / "work/hfrows" / (key + ".jer.json")
            spec.update(
                kind="plaintext", path=source, archive_text_member="full_text"
            )
        else:
            spec.update(
                kind="pdf_layout",
                path=path,
                source_sha256=row["binary_sha256"],
                intro_pages=pages,
                url=row["fixed_pdf_url"],
                source_extra={
                    "archive_url": row["binary_source"],
                    "member": row["binary_member"],
                },
            )
    if spec["kind"] == "plaintext":
        spec["text_ranges"] = [(s["line"], s["end_line"]) for s in segments]
    return spec


@contextmanager
def materialize(spec):
    if member := spec.get("archive_text_member"):
        archive = read(spec["path"])
        value = (
            archive["rows"][0]["full_text"]
            if member == "full_text"
            else archive[member]["text"]
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "archived.txt"
            path.write_bytes(value.encode("utf-8", "replace"))
            yield {**spec, "path": path}
    else:
        yield spec


def select(ids, group=None, external=None, on_error=None):
    specs, selected = [], set()

    def collect(key, loader, *args):
        selected.add(key)
        try:
            specs.append(loader(*args))
        except Exception as err:
            if on_error is None:
                raise
            on_error(key, err)

    if external:
        inputs = read(external)
        if not isinstance(inputs, list):
            raise ValueError("input file must contain an array of versioned records")

        def resolve(row):
            return {**row, "path": (external.parent / row["path"]).resolve()}

        for row in inputs:
            collect(row["doc_id"], resolve, row)
        return specs
    if group == "pilot":
        ids = PILOT
    if group in {"historical400", "reviewer-grounded"}:
        review_archive(ids, group, collect)
        if group == "historical400":
            print(f"{len(specs)} verified manuscript versions among 400 registered forums")
        return specs
    for split in ("dev", "test"):
        if group != split and not any(
            key.startswith("T-") == (split == "test") for key in ids
        ):
            continue
        for row in rows(DATA / "benchmark" / (split + ".jsonl")):
            if row["id"] in ids or group == split:
                collect(row["id"], benchmark, row)
    papers = read(DATA / "papers.json")
    sections, recovery = historical.sections(), read(DATA / "recovery.json")
    stats = {
        p["id"]: p.get("prose_words")
        for p in read(ROOT / "rounds/01/results.json")["papers"]
    }
    for row in papers:
        if row["id"] in ids or group == "historical":
            collect(row["id"], historical_spec, row, sections, recovery, stats)
    if PILOT[-1] in ids:
        collect(PILOT[-1], markdown_spec)
    if remaining := set(ids) - selected:
        review_archive(remaining, group, collect)
    missing = set(ids) - selected
    if missing and on_error is None:
        raise ValueError(
            "no registered same-version input for " + ", ".join(sorted(missing))
        )
    for key in sorted(missing):
        on_error(key, ValueError("no registered same-version input for " + key))
    return specs
