import unittest
from unittest.mock import patch

import numpy as np

from pipeline import alpha_factors as alpha
from pipeline import backtest_stats as stats
from pipeline import factors, sources
from scripts import backtest_factors as backtest


class Stage3Tests(unittest.TestCase):
    def test_registry_batch_equivalence_and_evidence(self):
        bundle = sources.DATA / "corpus/docs/A07-2023/latex"
        ir, content = (sources.read(bundle / name) for name in ("ir.json", "content.json"))
        before = factors.extract(ir, content)["factors"]
        result = alpha.evaluate(ir, content)
        sentences = {s["sid"]: s for s in ir["layer1_structure"]["sentences"]}
        self.assertEqual(len(alpha.FAMILIES), 7)
        self.assertEqual(len(result), 44)
        self.assertEqual(
            result["comparator_prompt_rate"].doc_value, before["prompts"] / before["sentences"]
        )
        self.assertEqual(
            result["comparison_sentence_share"].doc_value, before["comparison_sentence_share"]
        )
        for k, fn in alpha.REGISTRY.items():
            self.assertEqual(fn(ir, content), result[k])
            for span in result[k].span_scores:
                s = sentences[span["sid"]]
                self.assertEqual((span["block_id"], span["char_span"]), (s["block_id"], s["char_span"]))
                self.assertTrue(np.isfinite(span["score"]))

    def test_early_acronym_definition_requires_right_first_occurrence(self):
        def first(text):
            m = alpha.ACRONYM.search(text)
            return alpha.expanded_at(text, m.start(), m.end(), m[1])

        self.assertTrue(first("We use a convolutional neural network (CNN)."))
        self.assertFalse(first("CNN, our convolutional neural network (CNN), is large."))
        self.assertFalse(first("We tested our standard network (CNN)."))

    def test_historical_batch_uses_only_full_archive_including_pilot(self):
        def archive(ids, group, collect):
            for key in (sources.PILOT[-1], "second"):
                collect(key, lambda: {"doc_id": key, "source": "full"})

        with (
            patch.object(sources, "review_archive", side_effect=archive),
            patch.object(sources, "markdown_spec", side_effect=AssertionError("pilot excerpt")),
            patch.object(sources, "read", side_effect=AssertionError("unrelated registry")),
        ):
            selected = sources.select([], "historical400")
        self.assertEqual([s["doc_id"] for s in selected], [sources.PILOT[-1], "second"])

    def test_numeric_review_fields_respect_edition_and_note_denominators(self):
        notes = [
            {"id": "a", "text": "Recommendation: 6: accept\nCorrectness: 4: good\nConfidence: 3"},
            {"id": "b", "text": "Correctness: 2: flawed\nRecommendation: add ablations."},
        ]
        self.assertEqual(
            backtest.extract_scores(notes, 2023), {"rec": (6.0, 1), "correctness": (3.0, 2)}
        )
        new_form = [
            {
                "id": "c",
                "text": "Recommendation: add details\nrating: 5\npresentation: 3 good\nsoundness: 4",
            }
        ]
        self.assertEqual(
            backtest.extract_scores(new_form, 2025), {"rec": (5.0, 1), "presentation": (3.0, 1)}
        )

    def test_official_overlap_ties_and_flat_papers(self):
        sentences = [dict(sid=str(i), block_id="b", char_span=[10 * i, 10 * i + 9]) for i in range(4)]
        row = dict(doc_id="test-fixture", sentences=sentences)
        spans = [dict(**s, score=0.0) for s in sentences]
        # The quote crosses two sentences; random top-1 is 2/4, top-3 must hit.
        anchor = dict(block_id="b", char_span=[7, 14])
        result = stats.sentence_test([stats.locate(row, spans, anchor, {})])
        self.assertEqual(
            [result[k] for k in ("n", "informative", "auc", "hit1", "hit3", "lift3", "p3")],
            [1, 0, 0.5, 0.5, 1.0, 1.0, 1.0],
        )
        with self.assertRaisesRegex(ValueError, "outside"):
            stats.locate(row, spans, dict(block_id="different", char_span=[7, 14]), {})
        self.assertAlmostEqual(
            stats.top_hits(np.array([4, 3, 3, 0]), np.array([False, True, False, False]), 2), 0.5
        )

    def test_risk_controls_tied_quartiles_and_restricted_draws(self):
        rows = [
            dict(
                area=str(i % 2),
                year=2023,
                route="a",
                targets={"score": (i * 7) % 11},
                factors={"words": 500.0 + i, "signal": (i * 7) % 11, "area_only": i % 2},
            )
            for i in range(40)
        ]
        null = stats.doc_test(rows, "area_only", "score", "score", draws=29)
        self.assertIsNone(null["ic"])
        self.assertIsNone(stats.doc_test(rows, "words", "score", "score", draws=29)["p"])
        signal = stats.doc_test(rows, "signal", "score", "score", draws=29)
        self.assertAlmostEqual(signal["ic"], 1.0)
        self.assertEqual(signal["p"], 1 / 30)
        self.assertAlmostEqual(signal["ci_ic"][0], 1.0)
        self.assertEqual(signal["ci_ic"][2], 29)
        groups = [[0, 2], [1, 3], [4]]
        perm = stats.sample_indices(groups, 5, 20)
        for g in groups:
            self.assertTrue(np.all(np.sort(perm[:, g], axis=1) == g))
        self.assertAlmostEqual(stats.spread([0, 1, 1, 1], [0, 1, 2, 3])[0], 2.0)
        q = stats.bh(dict(a=0.01, b=None, c=0.2))
        self.assertAlmostEqual(q["a"], 0.03)
        self.assertAlmostEqual(q["c"], 0.3)
        self.assertIsNone(q["b"])

    def test_redundancy_counts_pairs_with_missing_values(self):
        rows = [
            dict(factors=dict(x=i, y=-i, constant=1, sparse=i if i < 2 else None)) for i in range(8)
        ]
        matrix, clusters = stats.redundancy(rows, ["x", "y", "constant", "sparse"])
        self.assertEqual(clusters, [["x", "y"]])
        self.assertTrue(np.isnan(matrix[0][3]))
        self.assertIsNone(matrix[2][2])
