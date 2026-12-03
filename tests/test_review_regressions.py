from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pymupdf
from docling_core.types.doc import (
    BoundingBox,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
)

from pipeline import corpus, sources
from pipeline.cli import main
from pipeline.comparator_experiment import analyze_comparative_claims
from pipeline.ir_builder import build_intro_ir
from pipeline.models import block_plain_text, run_bundle_qa, validate_against_schema
from pipeline.route_pdf import _should_stitch_paragraph, ingest_pdf_intro


class LayoutRegressionTests(unittest.TestCase):
    def test_caption_groups_without_reviewed_coordinates(self):
        doc = DoclingDocument(name="panels")
        doc.add_page(1, Size(width=400, height=500))

        def provenance(box, text=""):
            return ProvenanceItem(
                page_no=1,
                charspan=(0, len(text)),
                bbox=BoundingBox(l=box[0], t=box[1], r=box[2], b=box[3]),
            )

        def add_text(text, box):
            doc.add_text(label=DocItemLabel.TEXT, text=text, prov=provenance(box, text))

        add_text("Introduction", (30, 25, 200, 38))
        add_text("The panel colors include blue,", (30, 50, 250, 70))
        for start, label in [(30, "(a) First panel"), (145, "(b) Second panel")]:
            doc.add_picture(prov=provenance((start, 100, start + 100, 150)))
            add_text(label, (start, 155, start + 100, 166))
        add_text("Fig. 2. The two components.", (30, 172, 245, 185))
        add_text("Table II: Model counts", (30, 189, 245, 202))
        add_text("[4], and green.", (30, 207, 245, 220))
        add_text("Figure 2 shows both colors.", (30, 230, 245, 245))
        add_text("(a) This identifies a case in the prose.", (30, 254, 245, 270))
        add_text("Related Work", (30, 295, 245, 308))
        converter = SimpleNamespace(
            convert=lambda *a, **kw: SimpleNamespace(
                status=SimpleNamespace(value="success"), document=doc
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "example.pdf"
            with pymupdf.open() as file:
                page = file.new_page(width=400, height=500)
                for x in (30, 145):
                    page.draw_rect(pymupdf.Rect(x, 100, x + 100, 150))
                file.save(pdf)
            out = Path(tmp) / "bundle"
            ingest_pdf_intro(
                "example",
                "work:example",
                pdf,
                out,
                converter,
                {
                    "intro_pages": [1],
                    "version_role": "submitted",
                    "next_heading": "Related Work",
                },
            )
            content, _, _, figures = corpus.pieces(out)
            self.assertEqual([f["id"] for f in figures], ["fig_2"])
            figure = figures[0]
            self.assertEqual(figure["origin"], "docling_caption_cluster")
            self.assertEqual(len(figure["component_bboxes"]), 2)
            self.assertEqual(
                figure["subcaptions"], ["(a) First panel", "(b) Second panel"]
            )
            self.assertTrue((out / figure["png_relpath"]).is_file())
            lines = [block_plain_text(b) for b in content["blocks"]]
            self.assertEqual(
                lines,
                [
                    "Introduction",
                    "The panel colors include blue, [4], and green.",
                    "Figure 2 shows both colors.",
                    "(a) This identifies a case in the prose.",
                ],
            )
            self.assertEqual(len(content["blocks"][1]["source_spans"]), 2)
            noise = {n["text"] for n in content["stripped_noise"]}
            self.assertTrue(
                {
                    "Table II: Model counts",
                    "Fig. 2. The two components.",
                    "(a) First panel",
                }
                <= noise
            )

    def test_dangling_boundaries_and_source_spelling(self):
        content = sources.read(
            sources.DATA / "corpus/docs/A01-2025/pdf_layout/content.json"
        )
        paragraphs = [block_plain_text(b) for b in content["blocks"]]
        self.assertTrue(
            any(
                "AR/VR avatar generation" in p and "free-viewpoint" in p
                for p in paragraphs
            )
        )
        self.assertTrue(any("Uni-Render" in p for p in paragraphs))
        nodes = {k: [] for k in corpus.NODE_TABLE.values()}
        for ending, opening in [
            (",", "[57],"),
            (";", "(in particular)"),
            (" and", "[2]"),
        ]:
            blocks = [
                dict(
                    block_id=f"b{i:02d}",
                    type="paragraph",
                    source_spans=[{"page": 1}],
                    segments=[dict(t="text", v=text)],
                )
                for i, text in enumerate(
                    ["Previously observed" + ending, opening + " further evidence."], 1
                )
            ]
            self.assertTrue(
                _should_stitch_paragraph(blocks[0], block_plain_text(blocks[1]))
            )
            if ending in {",", ";"}:
                qa = run_bundle_qa({**content, "blocks": blocks}, nodes, [], [])
                self.assertEqual(qa["broken_ends"][0]["block_id"], "b01")
                self.assertEqual(qa["status"], "warn")
                if opening == "[57],":
                    self.assertEqual(qa["broken_starts"][0]["block_id"], "b02")
        markdown = (
            sources.DATA / "corpus/docs/A01-2023/pdf_layout/intro.md"
        ).read_text()
        self.assertEqual(
            sum(line.startswith("- We ") for line in markdown.splitlines()), 3
        )


class ContractRegressionTests(unittest.TestCase):
    def test_bulk_default_keeps_complete_bundle_in_local_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            md = path / "draft.md"
            md.write_text("# Introduction\n\nA development example.\n")
            spec = dict(
                doc_id="sample",
                work=dict(work_id="sample", title="Sample", external_ids={}),
                version_role="edited",
                kind="markdown",
                url="local:draft.md",
                path=md,
                source_sha256=sources.digest(md),
            )
            with (
                patch.object(sources, "LOCAL", path),
                patch.object(sources, "select", return_value=[spec]),
            ):
                main(["ingest", "--group", "dev"])
            self.assertEqual(corpus.verify(path / "corpus-dev"), (1, 1))

    def test_node_kind_controls_role(self):
        content = sources.read(sources.DATA / "corpus/docs/A07-2023/latex/content.json")
        roles = {
            "citation": ["paren", "integral"],
            "equation": ["term", "clause", "standalone"],
            "crossref": ["asset_ref", "section_ref"],
            "footnote_ref": ["footnote"],
            "url": ["url"],
        }
        for kind, allowed in roles.items():
            for role in {r for rr in roles.values() for r in rr}:
                content["blocks"][0]["segments"] = [
                    dict(t="node", ref="n1", surface="example", kind=kind, role=role)
                ]
                with self.subTest(kind=kind, role=role):
                    errors = validate_against_schema(
                        content, "bundle_content.schema.json"
                    )
                    self.assertEqual(not errors, role in allowed)

    def test_duplicate_work_id_and_provenance(self):
        src = sources.DATA / "corpus/docs/A07-2023/latex"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "corpus"
            shutil.copytree(src, root / "docs/A07-2023/latex")
            other = root / "docs/duplicate/latex"
            shutil.copytree(src, other)
            m = sources.read(other / "manifest.json")
            m["doc_id"] = "duplicate"
            m["extraction_id"] = "duplicate/latex"
            m["work_id"] = m["work"]["work_id"] = "work:duplicate"
            for ids in (
                m["work"]["external_ids"],
                {"arxiv_revision": "2205.14657v1"},
                {},
            ):
                m["work"]["external_ids"] = ids
                corpus.put(other / "manifest.json", m)
                with self.assertRaisesRegex(ValueError, "duplicate work identity"):
                    corpus.verify(root)
        for key in ("I022", "I035", "I086"):
            row = next(
                p for p in sources.read(sources.DATA / "papers.json") if p["id"] == key
            )
            expected = "unspecified" if key == "I086" else "published"
            self.assertEqual(
                sources.historical_version_role({**row, "id": "unrelated"}), expected
            )
        self.assertEqual(sources.markdown_spec()["work"]["venue_series"], "conf/iclr")

    def test_quantities_noun_phrases_shared_citations_and_comparators(self):
        import spacy

        paragraphs = [
            "Our first result holds. Accuracy increases by 12% in the second trial.",
            "The results of the methods that require labels differ across samples.",
            "Two systems work well [1, 2]. Both systems are available [1, 2].",
            "Our system improves the average score by 9.41% compared to the top-performing open-source LVLMs.",
            "Our system outperforms full finetuning.",
            "Our system outperforms random sampling.",
            "Our system outperforms previous methods.",
            "Our system improves accuracy on the test set.",
            "Our system outperforms TD3 over three epochs.",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            md = path / "draft.md"
            md.write_text("# Introduction\n\n" + "\n\n".join(paragraphs) + "\n")
            src = path / "input.json"
            corpus.put(
                src,
                [
                    dict(
                        doc_id="test",
                        work=dict(work_id="test", title="Test", external_ids={}),
                        version_role="edited",
                        kind="markdown",
                        url="local:draft.md",
                        path=md.name,
                        source_sha256=sources.digest(md),
                    )
                ],
            )
            root = path / "corpus"
            main(["ingest", "--input", str(src), "--corpus", str(root)])
            nlp = spacy.load("en_core_web_trf", exclude=["ner"])
            ir = build_intro_ir(root / "docs/test/markdown", nlp, "en_core_web_trf")
            self.assertEqual(corpus.verify(root), (1, 1))
        q = next(q for q in ir["layer2_entities"]["quant_values"] if "12%" in q["text"])
        self.assertEqual(paragraphs[0][q["char_start"] : q["char_end"]], q["text"])
        self.assertGreater(q["char_start"], len("Our first result holds."))
        sent = next(s for s in ir["layer3_syntax"] if "require labels" in s["text"])
        noun = next(n for n in sent["noun_chunks"] if n["head_lemma"] == "result")
        self.assertEqual(noun["extended_text"], "The results of the methods")
        self.assertTrue(
            any("require labels" in c["text"] for c in noun["attached_clauses"])
        )
        edges = [
            e for e in ir["layer4_graph"]["edges"] if e["type"] == "SHARES_CITATION"
        ]
        self.assertEqual(len({(e["src"], e["dst"]) for e in edges}), 1)
        self.assertEqual({e["meta"]["citation_key"] for e in edges}, {"1", "2"})
        comparisons = {c["sentence"]: c for c in analyze_comparative_claims(ir)}
        self.assertEqual(
            comparisons[paragraphs[3]]["comparator_np"],
            "the top-performing open-source LVLMs",
        )
        self.assertTrue(comparisons[paragraphs[3]]["should_prompt"])
        for i in (4, 5):
            self.assertEqual(
                comparisons[paragraphs[i]]["resolution"], "specified_procedure"
            )
            self.assertFalse(comparisons[paragraphs[i]]["should_prompt"])
        self.assertTrue(comparisons[paragraphs[6]]["should_prompt"])
        self.assertNotIn(paragraphs[7], comparisons)
        self.assertEqual(comparisons[paragraphs[8]]["comparator_np"], "TD3")
