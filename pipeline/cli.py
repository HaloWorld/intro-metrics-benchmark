"""Replayable versioned introduction extraction. Run python -m pipeline.cli --help."""

import argparse
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile

from . import corpus, sources
from .models import run_bundle_qa, write_bundle


@contextmanager
def transaction(destination):
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The parent directory is a stable advisory lock, even across a directory swap.
    lock = os.open(destination.parent, os.O_RDONLY)
    backup = destination.with_name("." + destination.name + ".previous")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if backup.exists() and not (backup / "documents.jsonl").is_file():
            raise ValueError("unrecognized recovery directory: " + str(backup))
        if backup.exists() and not destination.exists():
            backup.rename(destination)
        if destination.exists() and not (destination / "documents.jsonl").is_file():
            raise ValueError("output exists and is not a corpus: " + str(destination))
        if backup.exists():
            shutil.rmtree(backup)
        with tempfile.TemporaryDirectory(
            dir=destination.parent, prefix=".corpus-stage-"
        ) as tmp:
            stage = Path(tmp) / "corpus"
            if destination.is_dir():
                shutil.copytree(destination, stage)
            else:
                stage.mkdir()
            yield stage
            corpus.write_indexes(stage)
            corpus.verify(stage)
            if destination.exists():
                destination.rename(backup)
            try:
                stage.rename(destination)
            except BaseException:
                if backup.exists():
                    backup.rename(destination)
                raise
            if backup.exists():
                shutil.rmtree(backup)
    finally:
        os.close(lock)


def plaintext(spec, destination):
    from .route_markdown import tokenize_inline_nodes
    from scripts.corpus import ranges, join_lines

    raw = spec["path"].read_text()
    blocks = []
    nodes = {t: [] for t in corpus.NODE_TABLE.values()}
    counters = {"equation": 0, "crossref": 0, "citation": 0}
    if spec.get("registered_lines"):
        pages = [
            [x.strip() for x in p.splitlines() if x.strip()] for p in raw.split("\f")
        ]
        for pg, lo, hi in ranges(spec["registered_lines"]):
            source = pages[pg - 1]
            if hi > len(source):
                raise ValueError("registered page boundary outside archive")
            text = join_lines([(pg, i, source[i - 1]) for i in range(lo, hi + 1)]).text
            blocks.append((text, dict(page=pg, line_start=lo, line_end=hi)))
    else:
        lines = raw.splitlines()
        if spec.get("heading") and spec.get("next_heading"):
            lo = next(i for i, x in enumerate(lines) if x.strip() == spec["heading"])
            hi = next(
                i
                for i, x in enumerate(lines)
                if i > lo and x.strip() == spec["next_heading"]
            )
        else:
            lo, hi = 0, len(lines)
        blocks = [
            (lines[i].strip(), dict(line=i + 1))
            for i in range(lo, hi)
            if lines[i].strip()
        ]
    content = dict(
        schema_version="bundle-v1",
        doc_id=spec["doc_id"],
        asset_positions=[],
        stripped_noise=[],
        blocks=[
            dict(
                block_id=f"b{i:02d}",
                type="paragraph",
                source_spans=[span],
                segments=tokenize_inline_nodes(text, nodes, counters),
            )
            for i, (text, span) in enumerate(blocks, 1)
        ],
    )
    qa = run_bundle_qa(content, nodes, [], [], spec.get("baseline_words"))
    m = dict(
        schema_version="bundle-v1",
        doc_id=spec["doc_id"],
        work_id=spec["work"]["work_id"],
        ingest_route="plaintext",
        version_role=spec["version_role"],
        parser_engine="registered-text-v1",
        source={"kind": "plaintext"},
        qa=qa,
    )
    write_bundle(destination, m, content, nodes, [], [])
    return m


def ingest(spec, route, stage, args, engines):
    key = spec["doc_id"]
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", key):
        raise ValueError("invalid document ID")
    if (
        not spec["path"].is_file()
        and args.fetch
        and spec.get("split", "").startswith("stratified_")
    ):
        from scripts.fetch_benchmark_pdf import fetch

        fetch(key, spec["path"].parent)
    if not spec["path"].is_file() and args.fetch and spec.get("registered_lines"):
        from scripts.fetch_calibration import fetch

        fetch(
            next(
                p for p in sources.read(sources.DATA / "papers.json") if p["id"] == key
            )
        )
    if (
        not spec["path"].is_file()
        and args.fetch
        and spec.get("split", "").startswith("historical_")
        and spec["kind"] == "pdf_layout"
    ):
        from scripts.fetch_calibration import download

        spec["path"].parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=spec["path"].parent) as tmp:
            recovered = Path(tmp) / "source.pdf"
            download(spec["url"], recovered)
            sources.check_source(recovered, spec["source_sha256"])
            recovered.replace(spec["path"])
    sources.check_source(spec["path"], spec["source_sha256"])
    if spec["kind"] == "pdf_layout" and not spec.get("intro_pages"):
        raise ValueError(
            f"{key}: register the introduction page range before ingestion"
        )
    from .regions import reviewed_boxes

    meta = {
        **spec,
        "regions": reviewed_boxes(spec),
        "pdf_sha256": spec.get("pdf_sha256", spec["source_sha256"]),
    }
    if spec.get("arxiv_revision") and spec["version_role"] != "preprint":
        raise ValueError(f"{key}: arXiv source requires an exact preprint edition")
    existing = [
        sources.read(path)["work"]
        for path in sorted((stage / "docs").glob("*/*/manifest.json"))
    ]
    work = corpus.reconcile_work(spec["work"], existing)
    spec = {**spec, "work": work}
    wid = work["work_id"]
    reason = None
    with tempfile.TemporaryDirectory(dir=stage) as temp:
        work = Path(temp)
        bundle = work / "bundle"
        bundle.mkdir()
        if route == "latex":
            from .route_latex import ingest_latex_intro
            import subprocess

            archive = spec["path"] if spec["kind"] == "latex" else None
            archive_url = spec["url"]
            try:
                if archive is None:
                    archive, archive_url = sources.tex_archive(
                        spec["arxiv_revision"], args.source_cache, args.fetch
                    )
                tex = work / "tex"
                tex.mkdir()
                if spec["kind"] == "latex" and archive.suffix.lower() == ".tex":
                    shutil.copyfile(archive, tex / "main.tex")
                else:
                    sources.unpack_source(archive, tex)
                m = ingest_latex_intro(
                    key,
                    wid,
                    tex,
                    bundle,
                    work,
                    meta,
                    spec["path"] if spec["kind"] == "pdf_layout" else None,
                    spec.get("baseline_words"),
                )
                m["source"].update(
                    source_archive_sha256=sources.digest(archive),
                    source_archive_url=archive_url,
                )
                if spec["kind"] == "latex":
                    m["source"].update(kind="native_latex", pdf_sha256=None)
            except (
                OSError,
                tarfile.TarError,
                ValueError,
                subprocess.SubprocessError,
            ) as err:
                if (
                    args.route != "auto"
                    or spec["kind"] != "pdf_layout"
                    or (
                        args.group == "pilot"
                        and spec.get("arxiv_revision") in sources.TEX_PINS
                    )
                ):
                    raise
                reason = (
                    type(err).__name__
                    + ": "
                    + str(err)
                    .replace(str(work), "<work>")
                    .replace(str(args.source_cache), "<cache>")
                )
                shutil.rmtree(bundle)
                bundle.mkdir()
                route = "pdf_layout"
        if route == "pdf_layout":
            from .route_pdf import ingest_pdf_intro, make_docling_converter

            if "pdf" not in engines:
                from .model_assets import prepare

                engines["pdf"] = make_docling_converter(
                    artifacts_path=prepare(args.models, args.fetch)
                )
            m = ingest_pdf_intro(
                key,
                wid,
                spec["path"],
                bundle,
                engines["pdf"],
                meta,
                spec.get("baseline_words"),
            )
        elif route == "markdown":
            from .route_markdown import ingest_markdown_intro

            m = ingest_markdown_intro(
                key,
                wid,
                spec["path"],
                bundle,
                spec.get("heading"),
                spec.get("next_heading"),
                meta,
            )
        elif route == "plaintext":
            m = plaintext(spec, bundle)
        m.update(
            work=spec["work"],
            version_sha256=spec.get("pdf_sha256")
            or spec.get("source_extra", {}).get("manuscript_sha256")
            or spec["source_sha256"],
            extraction_id=key + "/" + route,
            split=spec.get("split"),
            parent_doc_id=spec.get("parent_doc_id"),
        )
        m["registered_mentions"] = spec.get("mentions", [])
        m["source"].update(
            url=spec["url"],
            input_sha256=spec["source_sha256"],
            source_role=spec.get("source_role", spec["version_role"]),
        )
        if spec.get("peer_review"):
            m["peer_review"] = spec["peer_review"]
        if spec.get("source_extra"):
            m["source"].update(spec["source_extra"])
        if reason:
            m["fallback"] = {"from": "latex", "reason": reason}
        from .quality import assess

        assess(bundle, m, spec)
        if m["qa"]["status"] == "fail":
            raise ValueError(f"{key}: " + str(m["qa"]))
        m["file_sha256"] = corpus.file_hashes(bundle)
        corpus.put(bundle / "manifest.json", m)
        previous_dir = stage / "docs" / key
        for previous in previous_dir.glob("*/manifest.json"):
            old = sources.read(previous)
            if old["version_sha256"] != m["version_sha256"]:
                raise ValueError(
                    f"{key}: source version changed; register a new document ID"
                )
            if route == old["ingest_route"] == "latex" and (
                old["source"]["source_archive_sha256"]
                != m["source"]["source_archive_sha256"]
            ):
                raise ValueError(
                    f"{key}: source archive differs from the registered extraction"
                )
        dest = previous_dir / route
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(exist_ok=True, parents=True)
        bundle.rename(dest)
        print(key, route, m["qa"]["status"], m["qa"]["clean_word_count"], flush=True)


def select_route(spec, requested):
    kind = spec["kind"]
    if requested == "auto":
        return "latex" if spec.get("arxiv_revision") or kind == "latex" else kind
    if requested != kind and not (
        requested == "latex" and kind == "pdf_layout" and spec.get("arxiv_revision")
    ):
        raise ValueError(
            f"{spec['doc_id']}: no registered {requested} source for this version"
        )
    return requested


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    def command(name):
        p = sub.add_parser(name)
        p.add_argument(
            "--corpus",
            type=Path,
            default=None if name == "ingest" else sources.DATA / "corpus",
        )
        return p

    p = command("ingest")
    selection = p.add_mutually_exclusive_group(required=True)
    selection.add_argument("--id", nargs="+", default=[])
    selection.add_argument(
        "--group",
        choices=[
            "pilot",
            "dev",
            "test",
            "historical",
            "historical400",
            "reviewer-grounded",
        ],
    )
    selection.add_argument(
        "--input", type=Path, help="JSON list of same-version source records"
    )
    p.add_argument(
        "--route",
        choices=["auto", "latex", "pdf_layout", "markdown", "plaintext"],
        default="auto",
    )
    p.add_argument(
        "--fetch", action="store_true", help="recover missing registered sources"
    )
    p.add_argument(
        "--source-cache", type=Path, default=sources.LOCAL / "corpus-sources"
    )
    p.add_argument(
        "--models",
        type=Path,
        default=Path(
            os.environ.get("DOCLING_ARTIFACTS_PATH", sources.LOCAL / "docling-models")
        ),
    )
    p = command("build-ir")
    p.add_argument("--id", nargs="+")
    p = command("verify-corpus")
    p.add_argument("--require-pass", action="store_true")
    p = command("render-md")
    p.add_argument("doc_id")
    p.add_argument("--route")
    args = parser.parse_args(argv)
    if args.cmd == "ingest":
        if args.corpus is None:
            args.corpus = sources.DATA / "corpus"
            if args.group and args.group != "pilot":
                args.corpus = sources.LOCAL / ("corpus-" + args.group)
                print("Corpus:", args.corpus)
        specs = sources.select(args.id, args.group, args.input)
        if not specs:
            raise ValueError("empty selection")
        with transaction(args.corpus) as stage:
            engines = {}
            for registered in specs:
                with sources.materialize(registered) as spec:
                    route = select_route(spec, args.route)
                    ingest(spec, route, stage, args, engines)
                    if (
                        args.group == "pilot"
                        and args.route == "auto"
                        and spec["doc_id"] in sources.DUAL
                    ):
                        ingest(spec, "pdf_layout", stage, args, engines)
    elif args.cmd == "verify-corpus":
        print("Verified documents and extractions:", corpus.verify(args.corpus))
        if args.require_pass and any(
            e["qa_status"] != "pass"
            for d in sources.rows(args.corpus / "documents.jsonl")
            for e in d["extractions"]
        ):
            raise ValueError("some extractions require review")
    elif args.cmd == "render-md":
        row = next(
            (
                r
                for r in sources.rows(args.corpus / "documents.jsonl")
                if r["doc_id"] == args.doc_id
            ),
            None,
        )
        if not row:
            raise ValueError("unknown document")
        eid = (
            f"{args.doc_id}/{args.route}"
            if args.route
            else row["primary_extraction_id"]
        )
        e = next((e for e in row["extractions"] if e["extraction_id"] == eid), None)
        if not e:
            raise ValueError("unknown extraction")
        sys.stdout.write(
            corpus.render_intro_md(*corpus.pieces(args.corpus / e["bundle_dir"]))
        )
    else:
        import spacy
        from .ir_builder import build_intro_ir

        nlp = spacy.load("en_core_web_trf", exclude=["ner"])
        with transaction(args.corpus) as stage:
            found = set()
            for path in sorted((stage / "docs").glob("*/*/manifest.json")):
                m = sources.read(path)
                if args.id and m["doc_id"] not in args.id:
                    continue
                build_intro_ir(path.parent, nlp, "en_core_web_trf")
                found.add(m["doc_id"])
                print(m["extraction_id"], flush=True)
            if not found or set(args.id or []) - found:
                raise ValueError("requested documents missing")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(str(exc))
