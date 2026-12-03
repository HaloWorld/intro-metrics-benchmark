from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pipeline import cli, corpus, factors, sources
from pipeline.route_pdf import DocItemLabel, restore_intro_column


class Stage2Tests(unittest.TestCase):
    def test_development_batch_does_not_open_held_out_manifest(self):
        original = Path.open

        def opened(path, *args, **kwargs):
            relative = (
                path.relative_to(sources.DATA / "benchmark")
                if path.is_relative_to(sources.DATA / "benchmark")
                else None
            )
            if relative and (
                relative.parts[0] in {"test", "test.jsonl"}
                or "test-draw" in relative.name
            ):
                self.fail(f"development batch opened {relative}")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", opened):
            self.assertEqual(len(sources.select([], "dev")), 120)
            corpus.indexes(sources.DATA / "corpus")

    def test_batch_failure_keeps_later_documents_and_ir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "draft.md").write_text("A short, complete paragraph.")

            def record(key, path):
                return dict(
                    doc_id=key,
                    kind="markdown",
                    path=path,
                    url="local:draft",
                    version_role="edited",
                    work=dict(work_id=key, title=key, external_ids={}),
                )

            corpus.put(
                root / "inputs.json",
                [
                    record("a", "draft.md"),
                    record("b", "absent.md"),
                    {"doc_id": "missing-registration"},
                    record("c", "draft.md"),
                ],
            )
            with self.assertRaisesRegex(ValueError, "2 failed"):
                cli.main(
                    [
                        "ingest",
                        "--corpus",
                        tmp,
                        "--input",
                        str(root / "inputs.json"),
                        "--continue-on-error",
                    ]
                )
            self.assertEqual(corpus.verify(root), (2, 2))
            with (
                patch("spacy.load"),
                patch(
                    "pipeline.ir_builder.build_intro_ir",
                    side_effect=[ValueError("bad"), {}],
                ) as build,
            ):
                with self.assertRaisesRegex(ValueError, "1 failed"):
                    cli.main(["build-ir", "--corpus", tmp, "--continue-on-error"])
            self.assertEqual(build.call_count, 2)
            self.assertEqual(
                [
                    (f["stage"], f["doc_id"], f["route"])
                    for f in sources.rows(root / "failures.jsonl")
                ],
                [
                    ("ingest", "missing-registration", "auto"),
                    ("ingest", "b", "markdown"),
                    ("build-ir", "a", "markdown"),
                ],
            )

    def test_identity_uses_only_relevant_records(self):
        rows = [
            dict(work_id=str(i), title=str(i), external_ids={"doi": str(i)})
            for i in range(1000)
        ]
        index = corpus.WorkIndex(rows)
        with patch.object(corpus, "identity", wraps=corpus.identity) as calls:
            self.assertEqual(
                corpus.reconcile_work(dict(rows[222], work_id="alias"), index)[
                    "work_id"
                ],
                "222",
            )
            self.assertLess(calls.call_count, 5)

    def test_registered_text_preserves_cross_line_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "manuscript.txt"
            path.write_text("Intro\nfirst long\nclaim in full.\n2 Methods")
            target = root / "bundle"
            cli.plaintext(
                dict(
                    doc_id="x",
                    path=path,
                    work={"work_id": "w"},
                    version_role="submitted",
                    text_ranges=[(2, 3)],
                ),
                target,
            )
            a = corpus.anchor(target, "long claim")
            self.assertEqual(
                (a["surface"], a["source_spans"]),
                ("long claim", [{"line": 2, "end_line": 3}]),
            )

    def test_markdown_list_hyphen_and_footnote_after_section(self):
        from pipeline.route_markdown import ingest_markdown_intro

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, dest = root / "draft.md", root / "bundle"
            src.write_text(
                "# Intro\n\n- A data-efficient method requiring little data.${}^{1}$\n\n# Next\n\n${}^{1}$ Archived note."
            )
            ingest_markdown_intro("d", "w", src, dest, "# Intro", "# Next", {})
            a = corpus.anchor(
                dest, "- A data-efficient method re- quiring little data."
            )
            self.assertEqual(
                a["surface"], "A data-efficient method requiring little data."
            )
            self.assertEqual(
                sources.read(dest / "nodes/footnotes.json")[0]["source_line"], 7
            )
            with self.assertRaisesRegex(ValueError, "0 locations"):
                corpus.anchor(dest, "A dataefficient method")
            src.write_text(src.read_text().split("# Next")[0] + "# Next")
            m = ingest_markdown_intro("d", "w", src, dest, "# Intro", "# Next", {})
            self.assertIn("footnote_definition_unavailable: fn1", m["qa"]["warnings"])
            self.assertIn("${}^{1}$", (dest / "prose_lines.txt").read_text())

    def test_nested_latex_paragraph_and_theorem(self):
        from pipeline.route_latex import ingest_latex_intro, LTX_NS

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text(r"\documentclass{article}\begin{document}")
            xml = f'<document xmlns="{LTX_NS}"><section xml:id="s"><title>Introduction</title><paragraph><title>Result</title><theorem xml:id="t"><para xml:id="p"><p>An explicit bound.</p></para></theorem></paragraph></section></document>'
            with (
                patch(
                    "pipeline.route_latex.run_latexml",
                    side_effect=lambda _, out, log: out.write_text(xml),
                ),
                patch(
                    "pipeline.route_latex.subprocess.check_output",
                    return_value="LaTeXML",
                ),
            ):
                m = ingest_latex_intro("x", "w", root, root / "bundle", root, {})
            self.assertEqual(m["qa"]["status"], "pass")
            self.assertIn(
                "An explicit bound.", (root / "bundle/prose_lines.txt").read_text()
            )

    def test_displaced_right_column(self):
        def row(text, x, y, w, label=DocItemLabel.TEXT):
            return (
                SimpleNamespace(label=label),
                [dict(page=2, bbox=[x, y, x + w, y + 10])],
                text,
            )

        items = [
            row("Author", 320, 30, 90),
            row("continued text", 320, 120, 200),
            row("Abstract", 40, 120, 90, DocItemLabel.SECTION_HEADER),
            row("1 Introduction", 40, 420, 120, DocItemLabel.SECTION_HEADER),
            row("opening", 40, 450, 240),
        ]
        result = restore_intro_column(items, 2, 600, "Introduction")
        self.assertEqual(
            [t for _, _, t in result],
            ["Author", "Abstract", "1 Introduction", "opening", "continued text"],
        )

    def test_factors_use_primary_text_and_real_spans(self):
        root = sources.DATA / "corpus/docs/A01-2025/pdf_layout"
        ir = sources.read(root / "ir.json")
        row = factors.extract(ir, sources.read(root / "content.json"))
        blocks = {b["block_id"]: b["text"] for b in ir["layer1_structure"]["blocks"]}
        sentences = {s["sid"]: s for s in ir["layer1_structure"]["sentences"]}
        self.assertEqual(row["factors"]["quantities"], 2)
        self.assertGreater(row["factors"]["figures"], 0)
        prose = [e["sid"] for e in row["evidence"] if e["kind"] == "sentence"]
        first = next(e for e in row["evidence"] if e["kind"] == "gap_marker")
        self.assertEqual(
            row["factors"]["first_gap_position"],
            prose.index(first["sid"]) / (len(prose) - 1),
        )
        for e in row["evidence"]:
            a, b = e["char_span"]
            self.assertTrue(0 <= a < b <= len(blocks[e["block_id"]]))
            if e["sid"]:
                self.assertEqual(sentences[e["sid"]]["block_id"], e["block_id"])
