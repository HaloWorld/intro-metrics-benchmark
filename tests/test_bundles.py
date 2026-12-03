from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import unittest
import xml.etree.ElementTree as ET

from pipeline import corpus, sources
from pipeline.cli import main, select_route
from pipeline.ir_builder import prepare_block_for_parser
from pipeline.models import block_plain_text, validate_against_schema
from pipeline.route_latex import _extract_tabular, NS
from pipeline.route_markdown import tokenize_inline_nodes
from pipeline.route_pdf import _should_stitch_paragraph, caption_neighbor

ROOT = sources.DATA / "corpus"


class PilotTests(unittest.TestCase):
    def test_original_page_readings(self):
        def normalized(text):
            return re.sub(r"[\W_]+", "", text.casefold())

        expected = sources.read(Path(__file__).parent / "fixtures/page-checks.json")
        docs = sources.rows(ROOT / "documents.jsonl")
        self.assertEqual(set(expected), {row["doc_id"] for row in docs})
        for row in docs:
            checks = expected[row["doc_id"]]
            for extraction in row["extractions"]:
                with self.subTest(extraction=extraction["extraction_id"]):
                    content, nodes, tables, figures = corpus.pieces(
                        ROOT / extraction["bundle_dir"]
                    )
                    blocks = [
                        normalized(block_plain_text(b)) for b in content["blocks"]
                    ]
                    text = "".join(blocks)
                    offset = 0
                    for quote in checks["in_order"]:
                        start = text.find(normalized(quote), offset)
                        self.assertGreaterEqual(start, 0, quote)
                        offset = start + len(normalized(quote))
                    for quote in checks.get("exclude", []):
                        self.assertNotIn(normalized(quote), text)
                    for phrases in checks.get("same_block", []):
                        self.assertTrue(
                            any(
                                all(normalized(p) in block for p in phrases)
                                for block in blocks
                            ),
                            phrases,
                        )
                    self.assertEqual(
                        {a["id"] for a in figures + tables}, set(checks["assets"])
                    )
                    if "list_items" in checks:
                        self.assertEqual(
                            sum(b["type"] == "list_item" for b in content["blocks"]),
                            checks["list_items"],
                        )
                    if "inline_equation_nodes" in checks:
                        self.assertEqual(
                            sum(e["mode"] == "inline" for e in nodes["equations"]),
                            checks["inline_equation_nodes"][extraction["route"]],
                        )
                    by_id = {t["id"]: t for t in tables}
                    if grid := checks.get("table_cells"):
                        table = by_id[grid["id"]]
                        self.assertEqual(
                            (table["headers"], table["rows"]),
                            (grid["headers"], grid["rows"]),
                        )
                    if refs := checks.get("reference_column"):
                        self.assertEqual(
                            [
                                sorted(map(int, re.findall(r"\d+", r[refs["index"]])))
                                for r in by_id[refs["id"]]["rows"]
                            ],
                            refs["rows"],
                        )

    def test_complete_bundle_indexes_and_views(self):
        self.assertEqual(corpus.verify(ROOT), (9, 11))
        docs = sources.rows(ROOT / "documents.jsonl")
        for key in sources.DUAL:
            row = next(r for r in docs if r["doc_id"] == key)
            self.assertEqual(row["primary_extraction_id"], key + "/latex")
            self.assertEqual(
                {e["route"] for e in row["extractions"]}, {"latex", "pdf_layout"}
            )
        a = sources.rows(ROOT / "annotations.jsonl")
        self.assertEqual(len(a), 6)
        self.assertEqual(
            sum("official_reviewer" == r["judge_provenance"].get("source") for r in a),
            1,
        )
        self.assertEqual(
            len(
                sources.read(ROOT / "slices.json")["stratified_test_600"][
                    "registered_doc_ids"
                ]
            ),
            600,
        )

    def test_cross_page_order_and_table_cells(self):
        base = ROOT / "docs/A07-2023"
        words = [
            (base / r / "prose_lines.txt").read_text().split()
            for r in ("latex", "pdf_layout")
        ]
        self.assertEqual(*words)
        self.assertIn("size of an object at the given location", " ".join(words[0]))
        for r in ("latex", "pdf_layout"):
            t = sources.read(base / r / "tables/table_1.json")
            self.assertEqual(t["page"], 2)
        for previous in ("paragraph", "list_item"):
            self.assertTrue(
                _should_stitch_paragraph(
                    {
                        "type": previous,
                        "segments": [{"t": "text", "v": "size of an object"}],
                    },
                    "at the given location.",
                )
            )
        self.assertFalse(
            _should_stitch_paragraph(
                {"type": "heading", "segments": []}, "at the given location."
            )
        )

    def test_reviewed_table_and_formula(self):
        latex = ROOT / "docs/A01-2025/latex"
        pdf = latex.parent / "pdf_layout"
        for d in (latex, pdf):
            t = sources.read(d / "tables/table_I.json")
            self.assertEqual((t["page"], len(t["headers"]), len(t["rows"])), (3, 7, 5))
            self.assertNotIn("[17]", t["rows"][0][-2])
        t = sources.read(latex / "tables/table_I.json")
        self.assertEqual(t["rows"][0][-1], "[17, 113, 100, 54]")
        self.assertNotIn("printed_cell_corrections", t)
        self.assertEqual(
            sources.read(pdf / "tables/table_I.json")["rows"][0][-1],
            "[17], [54], [100], [113]",
        )
        self.assertTrue(any(c["rowspan"] > 1 for row in t["source_cells"] for c in row))
        self.assertTrue(
            any(
                "adjacent_original" in c
                for c in sources.read(pdf / "tables/table_I.json")[
                    "printed_cell_corrections"
                ]
            )
        )
        f = next(
            n
            for n in sources.read(ROOT / "docs/I035/pdf_layout/nodes/equations.json")
            if n["mode"] == "display"
        )
        self.assertIsNone(f["latex"])
        self.assertTrue((ROOT / "docs/I035/pdf_layout" / f["png_relpath"]).is_file())
        prose = (pdf / "prose_lines.txt").read_text()
        self.assertEqual(prose.count("×"), 3)
        self.assertIn("> 30 FPS", prose)

    def test_cross_reference_and_proxy_offsets(self):
        nodes = {k: [] for k in corpus.NODE_TABLE.values()}
        segs = tokenize_inline_nodes(
            "Near a table and two chairs, see Table 1. As shown in [28], x holds [9].",
            nodes,
            {"citation": 0, "equation": 0, "crossref": 0},
        )
        self.assertEqual([r["surface"] for r in nodes["crossrefs"]], ["Table 1"])
        proxy, bound, detached, offsets = prepare_block_for_parser(
            {"segments": segs}, {r["id"]: r for r in nodes["crossrefs"]}
        )
        text = block_plain_text({"segments": segs})
        for item in bound:
            lo, hi = item["proxy_start"], item["proxy_end"]
            self.assertEqual(proxy[lo:hi], item["proxy_word"])
            self.assertEqual(text[offsets[lo][0] : offsets[hi - 1][1]], item["surface"])
        self.assertEqual([n["surface"] for n in detached], ["[9]"])
        self.assertIsNone(
            caption_neighbor(
                [(4, "figure", "2", (350, 220, 560, 232), "Figure 2: caption")],
                2,
                "figure",
                (341, 82, 533, 207),
            )
        )
        self.assertEqual(
            caption_neighbor(
                [(4, "figure", "2", (350, 220, 560, 232), "Figure 2: caption")],
                4,
                "figure",
                (341, 82, 533, 207),
            )[0],
            "2",
        )

    def test_complex_latex_table_and_makecell(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "case.tex").write_text(r"""\documentclass{article}
\begin{document}
\section{Introduction}
\begin{table}\begin{tabular}{ll}
\makecell{First\\Head} & Second\\
A & B\\
\end{tabular}\end{table}
\end{document}""")
            from pipeline.route_latex import run_latexml

            xml = path / "doc.xml"
            run_latexml(path / "case.tex", xml, path / "run.log")
            table = ET.parse(xml).find(".//l:table", NS)
            h, rows = _extract_tabular(table, {})
            self.assertEqual(h, ["First Head", "Second"])
            self.assertEqual(rows, [["A", "B"]])

    def test_structural_counterexamples(self):
        def syntax(key):
            return sources.read(ROOT / "docs" / key / "pdf_layout/ir.json")[
                "layer3_syntax"
            ]

        old = next(
            s
            for s in syntax("I022")
            if "previous studies that only showed" in s["text"]
        )
        self.assertTrue(
            any(
                n["head_lemma"] == "study" and n["attached_clauses"]
                for n in old["noun_chunks"]
            )
        )
        named = next(
            s
            for s in syntax("I035")
            if "Mucha et al." in s["text"] and "recent work" in s["text"]
        )
        self.assertTrue(
            any(
                "Mucha" in n["extended_text"] and n["citations"]
                for n in named["noun_chunks"]
            )
        )
        claims = [
            s
            for s in syntax("I086")
            if "outperforms baseline" in s["text"]
            or "including the best constant score" in s["text"]
        ]
        self.assertGreaterEqual(len(claims), 3)
        self.assertEqual(len({s["block_id"] for s in claims}), 1)

    def test_schema_and_payload_corruption(self):
        self.assertTrue(
            validate_against_schema({"blocks": []}, "bundle_content.schema.json")
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "corpus"
            bundle = path / "docs/A07-2023/latex"
            shutil.copytree(ROOT / "docs/A07-2023/latex", bundle)
            corpus.write_indexes(path)
            ir = sources.read(bundle / "ir.json")
            ir["parser_meta"]["content_sha256"] = "0" * 64
            corpus.put(bundle / "ir.json", ir)
            with self.assertRaisesRegex(ValueError, "stale or invalid IR"):
                corpus.verify(path)
            (bundle / "tables/table_1.png").unlink()
            with self.assertRaisesRegex(ValueError, "missing referenced image"):
                corpus.verify(path)


class CatalogTests(unittest.TestCase):
    def test_source_archive_with_internal_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex = root / "main.tex"
            tex.write_text(r"\section{Introduction}")
            archive = root / "paper.tar"
            with tarfile.open(archive, "w") as tar:
                tar.add(tex, arcname=tex.name)
                for name, kind in (
                    ("short.tex", tarfile.SYMTYPE),
                    ("copy.tex", tarfile.LNKTYPE),
                ):
                    link = tarfile.TarInfo(name)
                    link.type = kind
                    link.linkname = tex.name
                    tar.addfile(link)
            out = root / "unpacked"
            sources.unpack_source(archive, out)
            for name in ("short.tex", "copy.tex"):
                self.assertEqual((out / name).read_bytes(), tex.read_bytes())

    def test_incremental_batch_keeps_completed_documents(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "corpus"
            md = base / "draft.md"
            md.write_text("# Introduction\n\nA paragraph from the draft.\n")
            spec = base / "records.json"
            args = ["ingest", "--input", str(spec), "--corpus", str(root)]

            def record(key):
                return dict(
                    doc_id=key,
                    path=md.name,
                    kind="markdown",
                    url="local:draft.md",
                    source_sha256=sources.digest(md),
                    version_role="edited",
                    work={"work_id": key, "title": key, "external_ids": {}},
                )

            corpus.put(spec, [record("first"), record("second")])
            main(args)
            untouched = root / "docs/first/markdown/content.json"
            original_inode = untouched.stat().st_ino
            bad = dict(
                record("first"),
                peer_review={
                    "quote": "absent from this draft",
                    "review": {"note_id": "note", "url": "local:review"},
                },
            )
            corpus.put(spec, [record("second"), record("third"), bad])
            with self.assertRaisesRegex(ValueError, "annotation has 0 locations"):
                main(args)
            self.assertEqual(untouched.stat().st_ino, original_inode)
            self.assertEqual(corpus.verify(root), (3, 3))
            self.assertEqual(
                [r["doc_id"] for r in sources.rows(root / "documents.jsonl")],
                ["first", "second", "third"],
            )

    def test_external_markdown_replay_and_source_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "corpus"
            md = base / "draft.md"
            spec = base / "records.json"
            md.write_text(
                "# Introduction\n\nOne paragraph wraps\nacross two lines.\n\nA second paragraph.\n"
            )
            r = dict(
                doc_id="draft-v1",
                path="draft.md",
                kind="markdown",
                url="local:draft.md",
                version_role="edited",
                work={"work_id": "work:draft", "title": "Draft", "external_ids": {}},
            )
            corpus.put(spec, [r])
            args = ["ingest", "--input", str(spec), "--corpus", str(root)]
            main(args)
            body = root / "docs/draft-v1/markdown/prose_lines.txt"
            manifest = sources.read(body.with_name("manifest.json"))
            r["source_sha256"] = sources.digest(md)
            self.assertEqual(manifest["source"]["input_sha256"], r["source_sha256"])
            self.assertEqual(manifest["version_sha256"], r["source_sha256"])
            corpus.put(spec, [r])
            self.assertEqual(
                body.read_text().splitlines(),
                [
                    "Introduction",
                    "One paragraph wraps across two lines.",
                    "A second paragraph.",
                ],
            )
            before = {
                p.relative_to(root): sources.digest(p)
                for p in root.rglob("*")
                if p.is_file()
            }
            main(args)
            self.assertEqual(
                before,
                {
                    p.relative_to(root): sources.digest(p)
                    for p in root.rglob("*")
                    if p.is_file()
                },
            )
            md.write_text("modified edition")
            with self.assertRaisesRegex(ValueError, "checksum"):
                main(args)
            r["source_sha256"] = sources.digest(md)
            corpus.put(spec, [r])
            with self.assertRaisesRegex(ValueError, "source version changed"):
                main(args)
            self.assertEqual(
                before,
                {
                    p.relative_to(root): sources.digest(p)
                    for p in root.rglob("*")
                    if p.is_file()
                },
            )

    def test_version_and_identity(self):
        spec = sources.select(["I035"])[0]
        with self.assertRaisesRegex(ValueError, "no registered latex"):
            select_route(spec, "latex")
        preprint = sources.select(["C01-2023"])[0]
        self.assertEqual(preprint["arxiv_revision"], "2310.00967v3")
        self.assertEqual(select_route(preprint, "auto"), "latex")
        work = dict(
            work_id="native",
            title="A paper",
            year=2023,
            authors=["A"],
            external_ids={"doi": "10.1/ABC"},
        )
        alias = {
            **work,
            "work_id": "imported",
            "external_ids": {"doi": "https://doi.org/10.1/abc"},
        }
        self.assertEqual(corpus.reconcile_work(alias, [work])["work_id"], "native")
        with self.assertRaisesRegex(ValueError, "conflicting"):
            corpus.reconcile_work(
                {**work, "external_ids": {"doi": "10.1/other"}}, [work]
            )
