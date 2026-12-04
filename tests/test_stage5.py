import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from pipeline import (
    fullpaper as fp,
    fullpaper_protocol as spec,
    fullpaper_stats as metrics,
    fulltext as ft,
    sentence_oof as oof,
    sources,
)
from scripts.stage5_collect import Cache, collect


class Stage5Tests(unittest.TestCase):
    def test_registered_body_boundaries_and_locations(self):
        raw = [
            "# Paper",
            "Author and affiliation",
            "## 1 INTRODUCTION",
            "Never index the opening.",
            "## 2 Method",
            "We compare a control.",
            "## 3 Experiments",
            "The orchard trial compares pear yields across irrigation regimes.",
            "Table 2: Yield increased under irrigation.",
            "## 4 Limitations",
            "The dry season was excluded.",
            "## References",
            "Bibliography only: forged evidence.",
        ]
        src = ft.Source(Path("x.md"), "md", "", "## 2 Method", intro_heading="## 1 INTRODUCTION")
        chunks = ft.chunks_from_lines([(0, i, text) for i, text in enumerate(raw, 1)], src)
        all_text = " ".join(c["text"] for c in chunks)
        self.assertNotIn("opening", all_text)
        self.assertNotIn("forged", all_text)
        self.assertNotIn("affiliation", all_text)
        self.assertEqual(len({c["chunk_id"] for c in chunks}), len(chunks))
        self.assertTrue(
            any(c["kind"] == "limitation" and c["page_or_lines"] == "L11–11" for c in chunks)
        )
        index = ft.BodyIndex(chunks)
        self.assertEqual(index.retrieve("See Table 2 for the result.")[0]["target"], "table:2")
        self.assertEqual(index.retrieve("all outcomes", ["section:2"])[0]["section"], "2 Method")
        self.assertIn("orchard", index.retrieve("orchard pear irrigation regimes")[0]["text"])

    def test_pdf_split_heading_and_bibliography_without_metadata(self):
        from pymupdf import open as open_pdf

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper.pdf"
            with open_pdf() as doc:
                for lines in (
                    "Title\nAuthor\n1 Introduction\nThis is the opening.",
                    "Under review as a conference paper at ICLR 2025\n2\nMETHOD\nSome useful measurements.\n3 Discussion\nA specific caveat.",
                    "REFERENCES\nOnly bibliography data.",
                ):
                    p = doc.new_page()
                    p.insert_text((40, 50), lines)
                doc.save(path)
            chunks = ft.chunks_from_lines(
                ft.pdf_lines(path), ft.Source(path, "pdf", "", "2 METHOD", 2)
            )
        self.assertTrue(all(c["page_or_lines"] == "p2–2" for c in chunks))
        self.assertTrue(any(c["kind"] == "discussion" for c in chunks))
        self.assertNotIn("bibliography", str(chunks).lower())
        self.assertNotIn("2025", str(chunks))

    @unittest.skipUnless(
        (sources.LOCAL / "historical400/results/manuscripts.jsonl").is_file(),
        "registered local manuscripts required",
    )
    def test_all_historical_and_sampled_dev_only_open_manuscripts(self):
        import pymupdf

        ft.roster.cache_clear()
        ft.fed_texts.cache_clear()
        permitted = {
            (sources.LOCAL / "historical400/results/manuscripts.jsonl").resolve(),
            (sources.DATA / "benchmark/dev.jsonl").resolve(),
        }
        opened = set()
        normal, pdf_open = Path.open, pymupdf.open

        def guard(path):
            actual = Path(path).resolve()
            self.assertIn(actual, permitted)
            opened.add(actual)

        def guarded(path, *args, **kwargs):
            guard(path)
            return normal(path, *args, **kwargs)

        def guarded_pdf(path, *args, **kwargs):
            guard(path)
            return pdf_open(path, *args, **kwargs)

        with patch.object(Path, "open", guarded), patch.object(pymupdf, "open", guarded_pdf):
            hist, dev = ft.roster("historical400"), ft.roster("dev")
            keys = spec.draw_dev(set(dev) - fp.SEEN)[:4]
            permitted.update(src.path.resolve() for src in hist.values())
            permitted.update(dev[k].path.resolve() for k in keys)
            for cohort, ids in (("historical400", hist), ("dev", keys)):
                for key in ids:
                    chunks = ft.read_body(cohort, key)
                    self.assertGreater(len(chunks), 3, key)
                    self.assertTrue(
                        all(c["text"] and c["section"] and c["page_or_lines"] for c in chunks), key
                    )
            for cohort, key in (
                ("test", "T-A01-2024-01"),
                ("holdout", "I099"),
                ("dev", "../other"),
            ):
                with self.assertRaises(ValueError):
                    ft.read_body(cohort, key)
        self.assertEqual(opened, permitted)
        self.assertEqual(len(hist), 132)

    def test_order_of_numeric_risks_and_repaired_markdown_boundary(self):
        ranked = [
            dict(sid=s, risk_score=score, issue_type="unclear_claim", reason="Specify the scope.")
            for s, score in (("a", 62.5), ("b", 90))
        ]
        req = fp.request(
            "intro", {"sentences": [["a", "b0", "A."], ["b", "b0", "B."]], "captions": []}
        )
        fp.validate("intro", req, {"ranking": ranked})
        self.assertEqual(
            fp.top_ids("doc", ["a", "b"], {r["sid"]: r["risk_score"] for r in ranked}, 1), ["b"]
        )
        lines = [
            "## 1 INTRODUCTION",
            "Opening only. 2 SYSTEM MODEL",
            "The actual system definition.",
            "## 3 Method",
            "Measurements are here.",
            "## 6 Conclusion",
            "The main finding.",
            "## References",
            "Excluded reference.",
        ]
        chunks = ft.chunks_from_lines(
            [(0, i, t) for i, t in enumerate(lines, 1)],
            ft.Source(Path("paper.md"), "md", "", "## 6 Conclusion", intro_heading=lines[0]),
        )
        self.assertEqual(chunks[0]["section"], "2 SYSTEM MODEL")
        self.assertIn("system definition", chunks[0]["text"])
        self.assertNotIn("Opening only", str(chunks))

    def test_frozen_draw_union_and_absent_scores(self):
        keys = [f"article{i:03}" for i in range(112)]
        self.assertEqual(spec.draw_dev(keys), spec.draw_dev(reversed(keys)))
        self.assertEqual(len(set(spec.draw_dev(keys))), 30)
        sids = [f"s{i:03}" for i in range(12)]
        row = dict(
            doc_id="fixture",
            sentences=[{"sid": s} for s in sids],
            scores={k: list(range(12)) for k in spec.CLEAN},
        )
        intro = dict(
            sentences=[[s, "b1", f"Testing a separate condition {s}."] for s in sids], captions=[]
        )
        chunks = [
            dict(
                chunk_id=f"c{i}",
                section=f"{2 + i} Results",
                page_or_lines="p2–2",
                text=f"Tested condition {i}.",
                kind="body",
                target="",
            )
            for i in range(6)
        ]
        chunks[-1]["kind"] = "limitation"
        packet = fp.verify_packet(
            row,
            intro,
            {s: ([], []) for s in sids},
            [{"sid": s, "risk_score": 90 - i} for i, s in enumerate(sids[:5])],
            chunks,
        )
        self.assertEqual(set(packet["candidates"]), set(sids[:5] + sids[-5:]))
        duplicate = [{"sid": s, "risk_score": 90 - i} for i, s in enumerate(sids[:4] + sids[:1])]
        recovered = fp.verify_packet(row, intro, {s: ([], []) for s in sids}, duplicate, chunks)
        tied_fifth = fp.top_ids("fixture", sids[4:], dict.fromkeys(sids[4:], 0.0), 1)
        self.assertEqual(set(recovered["candidates"]), set(sids[:4] + tied_fifth + sids[-5:]))
        for refs in packet["candidates"].values():
            self.assertTrue(set(refs) <= packet["body"].keys())
            self.assertIn("c5", refs)
            self.assertIn(len(refs), (4, 5))
        req = fp.request("verify", packet)
        self.assertEqual(
            set(json.loads(req["input"])), {"sentences", "captions", "candidates", "body"}
        )
        self.assertNotIn("fixture", req["input"])
        self.assertFalse(req["store"])
        self.assertTrue(req["text"]["format"]["strict"])
        with self.assertRaises(ValueError):
            collect("dev", ["not-in-the-draw"], {}, None)

    def test_cache_exact_inputs_budget_and_raw_response_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.jsonl"
            cache = Cache(path, limit=1)
            pkt = dict(sentences=[["s1", "b1", "We compare two groups."]], captions=[])
            req = fp.request("intro", pkt)
            expected = {
                "ranking": [
                    dict(
                        sid="s1",
                        risk_score=72.5,
                        issue_type="unclear_claim",
                        reason="Which groups?",
                    )
                ]
            }
            calls = []

            def remote(key, body):
                calls.append(json.loads(body))
                return expected, dict(input_tokens=8, output_tokens=12)

            self.assertEqual(
                cache.batch("dev", "intro", {"a": req}, "fixture", remote)["a"], expected
            )
            reopened = Cache(path, limit=1)
            self.assertEqual(reopened.batch("dev", "intro", {"a": req})["a"], expected)
            with self.assertRaisesRegex(RuntimeError, "CALL_BUDGET"):
                reopened.batch("dev", "intro", {"b": req}, "fixture", remote)
            with self.assertRaisesRegex(ValueError, "STALE_CACHE_INPUT"):
                reopened.batch(
                    "dev", "intro", {"a": dict(req, max_output_tokens=99)}, "fixture", remote
                )
            self.assertEqual(len(calls), 1)
            broken = Cache(Path(tmp) / "broken.jsonl")
            with self.assertRaisesRegex(ValueError, "SCHEMA_INVALID"):
                broken.batch(
                    "dev", "intro", {"a": req}, "fixture", lambda k, b: ({"missing": "value"}, {})
                )
            self.assertEqual(
                Cache(broken.path).rows["dev", "a", "intro"]["result"], {"missing": "value"}
            )

    def test_verify_schema_encodes_conditional_fields(self):
        req = fp.request("verify", dict(candidates={"s1": ["c1"]}))
        assessment = dict(
            verdict="supported_by_body", mismatch_type="none", severity=25, actionable_fix=""
        )
        item = {"s1": {"supported": dict(assessment=assessment, body_evidence_ref="c1")}}
        fp.validate("verify", req, item)
        self.assertEqual(fp.verdicts(item)["s1"], dict(**assessment, body_evidence_ref="c1"))
        for change in [
            dict(severity=26),
            dict(actionable_fix="Add data"),
            dict(mismatch_type="undefined_concept"),
        ]:
            with self.assertRaisesRegex(ValueError, "SCHEMA_INVALID"):
                fp.validate(
                    "verify",
                    req,
                    {
                        "s1": {
                            "supported": dict(
                                assessment=assessment | change, body_evidence_ref="c1"
                            )
                        }
                    },
                )
        with self.assertRaises(ValueError):
            fp.validate(
                "verify",
                req,
                {"s1": {"supported": dict(assessment=assessment, body_evidence_ref="c9")}},
            )

    def test_publication_footers_are_filtered_before_new_dispatch(self):
        byline = "A. Example is with the Example University, Research Department"
        header = "2024 IEEE International Conference on Example Systems"
        footnote = "Flexi- a https://orcid.org/0000-0000-0000-0000 ble scheduling (Smith, 2022)."
        intro = dict(
            sentences=[["s1", "b1", footnote], ["s2", "b1", byline]],
            captions=["Proceedings published by Example Press.", "Table 1. Cost."],
        )
        clean = fp.safe_intro(intro)
        self.assertEqual(
            clean["sentences"],
            [["s1", "b1", "Flexible scheduling (Smith, 2022)."], ["s2", "b1", ""]],
        )
        self.assertEqual(clean["captions"], ["Table 1. Cost."])
        chunks = ft.safe_chunks(
            [
                dict(section=header, text="Useful result. ACKNOWLEDGMENT We thank the organizers."),
                dict(section="3 Results", text="This version posted June 1, 2024."),
            ]
        )
        self.assertEqual(chunks, [dict(section="Body", text="Useful result.")])
        self.assertTrue(fp.has_metadata(intro))
        self.assertFalse(fp.has_metadata(clean))
        self.assertEqual(ft.without_metadata("12345 Example City, Email:"), "")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Cache(Path(tmp) / "cache.jsonl")
            with self.assertRaisesRegex(ValueError, "MANUSCRIPT_METADATA"):
                cache.batch(
                    "dev",
                    "intro",
                    {"paper": fp.request("intro", intro)},
                    "fixture",
                    lambda *_: self.fail("metadata reached transport"),
                )
            self.assertEqual(cache.attempts, 0)

    def test_top_k_ties_recall_and_selective_denominators(self):
        scores = np.zeros(10)
        y = np.array([True, True] + [False] * 8)
        values = metrics.paper_metrics(scores, y)
        self.assertAlmostEqual(values[0], 0.5)
        self.assertAlmostEqual(values[1], 0.2)
        self.assertAlmostEqual(values[4], 1 - 1 / 45)
        self.assertAlmostEqual(values[-1], 0.8)
        rows = {k: {"sentences": [{"sid": "a"}, {"sid": "b"}]} for k in ("p", "q", "clean")}
        predictions = {
            k: {"verified": {"a": {"verdict": v, "severity": s}}}
            for k, s, v in [
                ("p", 75, "needs_qualification"),
                ("q", 22, "supported_by_body"),
                ("clean", 60, "needs_qualification"),
            ]
        }
        labels = {k: np.array([True, False]) for k in ("p", "q")}
        alerts = metrics.selective(["p", "q"], ["clean"], rows, predictions, labels)
        self.assertEqual(alerts["severity60"]["coverage"], 2 / 3)
        self.assertEqual(alerts["severity60"]["case_top1_given_alert"], 1)
        self.assertEqual(alerts["severity75"]["controls_triggered"], 0)

    def test_outer_fold_training_excludes_held_paper_and_controls(self):
        rows = {k: {"tokens": [4, 5]} for k in ("a", "b", "c", "ctrl")}
        labels = {k: np.array([False, True]) for k in ("a", "b", "c")}
        columns = {
            k: dict(x=np.array([[i], [i + 1.0]]), y=labels.get(k), doc=k)
            for i, k in enumerate(rows)
        }
        original = oof.predict

        def checked(train, targets, columns):
            self.assertTrue({p["doc"] for p in train}.isdisjoint(p["doc"] for p in targets))
            self.assertEqual(targets[-1]["doc"], "ctrl")
            return original(train, targets, columns)

        with patch.object(oof, "predict", checked):
            summary, raw = metrics.evaluate(
                list(labels), ["ctrl"], rows, columns, {}, {"hybrid": "logit"}, labels
            )
        self.assertEqual(summary["hybrid"]["n"], len(raw["hybrid"]))
        pair = metrics.paired_audit(
            [
                dict(
                    stage5_useful=True,
                    stage4_useful=False,
                    severity=20,
                    verdict="supported_by_body",
                )
            ]
        )
        self.assertEqual(pair["stage5_only"], 1)
        self.assertIsNone(pair["severity60"]["precision"])
