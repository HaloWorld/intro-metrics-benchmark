from pathlib import Path
import shutil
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
        grid = sources.read(sources.DATA / "pilot/page-checks.json")["A07-2023"][
            "table_cells"
        ]
        for r in ("latex", "pdf_layout"):
            t = sources.read(base / r / "tables/table_1.json")
            self.assertEqual((t["headers"], t["rows"]), (grid["headers"], grid["rows"]))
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
        checks = sources.read(pdf / "manifest.json")["qa"]["source_page_checks"]
        self.assertEqual(
            checks["inline_equation_nodes"], {"expected": 4, "observed": 0}
        )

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
            shutil.copytree(ROOT, path)
            file = path / "docs/A07-2023/latex/tables/table_1.png"
            file.write_bytes(file.read_bytes() + b"changed")
            with self.assertRaisesRegex(ValueError, "checksum"):
                corpus.verify(path)


class CatalogTests(unittest.TestCase):
    def test_external_markdown_replay_and_atomic_failure(self):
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
                source_sha256=sources.digest(md),
                version_role="edited",
                work={"work_id": "work:draft", "title": "Draft", "external_ids": {}},
            )
            corpus.put(spec, [r])
            args = ["ingest", "--input", str(spec), "--corpus", str(root)]
            main(args)
            body = root / "docs/draft-v1/markdown/prose_lines.txt"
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
