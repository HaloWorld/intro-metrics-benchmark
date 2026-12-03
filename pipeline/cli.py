"""Replayable versioned introduction extraction. Run python -m pipeline.cli --help."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
from xml.etree.ElementTree import ParseError

from . import corpus, sources
from .models import render_intro_md, run_bundle_qa, write_bundle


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
    elif spec.get("text_ranges"):
        # Reconstruct the archive's registered segments from the hashed manuscript.
        # A PDF text-layer line is often only a fraction of a sentence.
        lines = raw.splitlines()
        for lo, hi in spec["text_ranges"]:
            text = " ".join(line.strip() for line in lines[lo - 1 : hi])
            blocks.append((text, dict(line=lo, end_line=hi)))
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
    qa = run_bundle_qa(
        content,
        nodes,
        [],
        [],
        spec.get("baseline_words"),
        mentions=spec.get("mentions", ()),
        plaintext=True,
    )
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


def ingest(spec, route, args, engines, attempt=None):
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
            sources.check_source(recovered, spec.get("source_sha256"))
            recovered.replace(spec["path"])
    if args.input is not None and spec.get("source_sha256") is None:
        spec["source_sha256"] = sources.digest(spec["path"])
    else:
        sources.check_source(spec["path"], spec.get("source_sha256"))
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
    wid = spec["work"]["work_id"]
    doc_dir = args.corpus / "docs" / key
    doc_dir.mkdir(parents=True, exist_ok=True)
    version_sha = (
        spec.get("pdf_sha256")
        or spec.get("source_extra", {}).get("manuscript_sha256")
        or spec["source_sha256"]
    )
    previous = {p.parent.name: sources.read(p) for p in doc_dir.glob("*/manifest.json")}
    if any(m["version_sha256"] != version_sha for m in previous.values()):
        raise ValueError(f"{key}: source version changed; register a new document ID")
    reason = None
    with tempfile.TemporaryDirectory(dir=doc_dir, prefix=".ingest-") as temp:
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
                if m["qa"]["status"] == "fail":
                    raise ValueError("LaTeX bundle failed QA: " + str(m["qa"]["schema_errors"][:2]))
                m["source"].update(
                    source_archive_sha256=sources.digest(archive),
                    source_archive_url=archive_url,
                )
                if spec["kind"] == "latex":
                    m["source"].update(kind="native_latex", pdf_sha256=None)
            except (
                OSError,
                EOFError,
                tarfile.TarError,
                ParseError,
                ValueError,
                subprocess.SubprocessError,
            ) as err:
                if (
                    args.route != "auto"
                    or spec["kind"] != "pdf_layout"
                    or args.group == "pilot"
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
                if attempt is not None:
                    attempt.update(route=route, fallback={"from": "latex", "reason": reason})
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
            version_sha256=version_sha,
            extraction_id=key + "/" + route,
            split=spec.get("split"),
            parent_doc_id=spec.get("parent_doc_id"),
        )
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
        if m["qa"]["status"] == "fail":
            raise ValueError(f"{key}: " + str(m["qa"]))
        if any(
            corpus.version_identity(old) != corpus.version_identity(m)
            for other, old in previous.items()
            if other != route
        ):
            raise ValueError(f"{key}: extraction routes disagree on document version")
        if (
            route == "latex"
            and route in previous
            and (
                m["source"]["source_archive_sha256"]
                != previous[route]["source"]["source_archive_sha256"]
            )
        ):
            raise ValueError(
                f"{key}: source archive differs from the registered extraction"
            )
        corpus.put(bundle / "manifest.json", m)
        # Check review quotes before publishing their primary extraction.
        primary = min(previous.keys() | {route}, key=corpus.route_priority)
        labels = corpus.annotations(bundle, m) if route == primary else []
        destination = doc_dir / route
        if destination.exists():
            shutil.rmtree(destination)
        bundle.rename(destination)
        print(key, route, m["qa"]["status"], m["qa"]["clean_word_count"], flush=True)
        return m["extraction_id"], labels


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


def log_failure(args, doc_id, route, error, **details):
    args.corpus.mkdir(parents=True, exist_ok=True)
    record = dict(
        stage=args.cmd,
        doc_id=doc_id,
        route=route,
        error=f"{type(error).__name__}: {error}",
        **details,
    )
    with (args.corpus / "failures.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(doc_id, route, record["error"], file=sys.stderr, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    def command(name):
        p = sub.add_parser(name)
        if name in ("ingest", "build-ir"):
            p.add_argument(
                "--continue-on-error",
                action="store_true",
                help="log individual failures, finish the batch, then exit nonzero",
            )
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
    failed = 0
    if args.cmd == "ingest":
        if args.corpus is None:
            args.corpus = sources.DATA / "corpus"
            if args.group and args.group != "pilot":
                args.corpus = sources.LOCAL / ("corpus-" + args.group)
                print("Corpus:", args.corpus)

        def selection_error(doc_id, error):
            nonlocal failed
            log_failure(args, doc_id, args.route, error)
            failed += 1

        specs = sources.select(
            args.id,
            args.group,
            args.input,
            on_error=selection_error if args.continue_on_error else None,
        )
        if not specs and not failed:
            raise ValueError("empty selection")
        works_path = args.corpus / "works.jsonl"
        works = corpus.WorkIndex(sources.rows(works_path) if works_path.exists() else ())
        engines = {}
        updated_labels = {}
        try:
            for registered in specs:
                route = args.route
                attempt = {}
                try:
                    route = select_route(registered, route)
                    with sources.materialize(registered) as spec:
                        spec = {
                            **spec,
                            "work": corpus.reconcile_work(spec["work"], works),
                        }
                        routes = [route]
                        if (
                            args.group == "pilot"
                            and args.route == "auto"
                            and spec["doc_id"] in sources.DUAL
                        ):
                            routes.append("pdf_layout")
                        for route in routes:
                            eid, labels = ingest(spec, route, args, engines, attempt)
                            updated_labels[eid] = labels
                            works.add(spec["work"])
                except Exception as err:
                    if not args.continue_on_error:
                        raise
                    log_failure(
                        args,
                        registered["doc_id"],
                        attempt.pop("route", route),
                        err,
                        **attempt,
                    )
                    failed += 1
        finally:
            if updated_labels:
                corpus.write_indexes(args.corpus, updated_labels)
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
        sys.stdout.write(render_intro_md(*corpus.pieces(args.corpus / e["bundle_dir"])))
    else:
        import spacy
        from .ir_builder import build_intro_ir

        nlp = spacy.load("en_core_web_trf", exclude=["ner"])
        docs = sources.rows(args.corpus / "documents.jsonl")
        if not docs or set(args.id or []) - {row["doc_id"] for row in docs}:
            raise ValueError("requested documents missing")
        for row in docs:
            if args.id and row["doc_id"] not in args.id:
                continue
            for extraction in row["extractions"]:
                try:
                    build_intro_ir(
                        args.corpus / extraction["bundle_dir"], nlp, "en_core_web_trf"
                    )
                except Exception as err:
                    if not args.continue_on_error:
                        raise
                    log_failure(args, row["doc_id"], extraction["route"], err)
                    failed += 1
                    continue
                print(extraction["extraction_id"], flush=True)
    if failed:
        raise ValueError(f"{failed} failed; see {args.corpus / 'failures.jsonl'}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(str(exc))
