import copy
import unittest
from unittest.mock import patch

import numpy as np

from pipeline import (
    backtest_stats as stats,
    sentence_alpha as alpha,
    sentence_semantics as sem,
    sources,
)


class Stage4Tests(unittest.TestCase):
    def test_sparse_residual_ranks_require_five_raw_nonmodal_papers(self):
        rows = [
            dict(
                area="A",
                year=2023,
                route="pdf",
                factors={"words": 400 + i, "rare": int(i == 124)},
                targets={"critic": i % 3 == 0},
            )
            for i in range(126)
        ]
        for support in (1, 4, 5):
            for i, row in enumerate(rows):
                row["factors"]["rare"] = int(i < support)
            result = stats.doc_test(rows, "rare", "critic", "binary", draws=19)
            self.assertEqual(result["nonmodal_n"], support)
            if support < 5:
                self.assertIsNone(result["ic"])
                self.assertIsNone(result["p"])
                self.assertIn("degenerate", result)
            else:
                self.assertIsNotNone(result["ic"])

    def test_new_ir_and_semantic_inputs_align_with_primary_body(self):
        directory = sources.DATA / "corpus/docs/A07-2023/latex"
        ir, content = (sources.read(directory / f) for f in ("ir.json", "content.json"))
        sentences, contexts, _, _ = sem.inputs(ir, content)
        values = alpha.evaluate_ir(ir, content)
        self.assertEqual(list(values), list(alpha.IR))
        for factor in values.values():
            self.assertEqual([s["sid"] for s in factor.span_scores], [s["sid"] for s in sentences])
            self.assertTrue(all(np.isfinite(s["score"]) for s in factor.span_scores))
        a = np.array([r["score"] for r in values["author_unsupported_claim"].span_scores])
        b = np.array([r["score"] for r in values["background_unsupported_claim"].span_scores])
        self.assertFalse(np.any(a * b))
        self.assertEqual(values["sentence_rel_pos"].span_scores[-1]["score"], 1)
        for i, s in enumerate(sentences):
            self.assertNotIn(s["text"], contexts[i])
        packet = sem.llm_payload(ir, content)
        record = dict(
            doc_id=ir["doc_id"],
            input_sha256=sem.digest([sem.LLM_PROMPT, packet]),
            scores=[[s["sid"], 1, 2, 3] for s in sentences],
        )
        self.assertEqual(sem.llm_results(ir, content, record)[sem.LLM[1]].doc_value, 2)
        swapped = copy.deepcopy(record)
        swapped["scores"].reverse()
        with self.assertRaises(ValueError):
            sem.llm_results(ir, content, swapped)

    def test_semantic_leave_one_out_and_contradiction_column(self):
        s = [dict(sid=str(i), block_id=b) for i, b in enumerate(["a", "a", "b"])]
        for row in s:
            row["text"] = row["sid"]

        def probs(p, h, limit):
            return np.tile([0.2, 0.7, 0.1], (len(p), 1))

        with (
            patch.object(sem, "embeddings", return_value=np.array([[1, 0], [1, 0], [0, 1]])),
            patch.object(sem, "probabilities", side_effect=probs),
        ):
            _, scores = sem.semantic_values(s, ["1", "0", ""], {"b"})
        np.testing.assert_allclose(scores[2, :5], [1, 1, 1, 0, 0])
        np.testing.assert_allclose(scores[0, 3:5], [0.3, 0.2])


class Stage4FoldTests(unittest.TestCase):
    def test_train_only_transforms_and_paper_exclusion(self):
        from pipeline import sentence_oof as oof

        train = [
            dict(x=np.array([[0.0], [1.0], [2.0]]), y=np.array([False, False, True]))
            for _ in range(4)
        ]
        held = dict(x=np.array([[0.5], [1.0], [1.5]]), y=np.array([True, False, False]))
        extreme = dict(x=np.array([[1e10], [-1e10]]))
        before = oof.predict(train, [held], [0])
        after = oof.predict(train, [dict(x=held["x"], y=~held["y"]), extreme], [0])
        np.testing.assert_allclose(before["rank"][0], [1 / 3, 1 / 2, 2 / 3])
        for m in oof.METHODS:
            np.testing.assert_array_equal(before[m][0], after[m][0])
        docs = {str(i): dict(x=d["x"] + i / 10, y=d["y"].copy()) for i, d in enumerate(train)}
        checked = []

        def guard(training, target, cols):
            train_ids, target_ids = {id(x) for x in training}, {id(x) for x in target}
            self.assertFalse(train_ids & target_ids)
            checked.append((len(training), len(target)))
            return before_predict(training, target, cols)

        before_predict = oof.predict
        with patch.object(oof, "predict", side_effect=guard):
            original = oof.lopo(docs, [], {"A": [0], "B": [0], "C": [0]})
        self.assertIn((3, 1), checked)
        self.assertIn((2, 2), checked)
        # Flipping just the held paper's labels must change neither its chosen
        # model nor any of its out-of-fold sentence predictions.
        docs["0"]["y"] = ~docs["0"]["y"]
        changed = oof.lopo(docs, [], {"A": [0], "B": [0], "C": [0]})
        self.assertEqual(original[3]["0"], changed[3]["0"])
        for name in original[1]:
            np.testing.assert_allclose(original[1][name][0], changed[1][name][0])

    def test_nonlong_conditions_on_eligible_anchors_and_ties_at_five(self):
        from pipeline import sentence_oof as oof

        rows = {"a": {"tokens": [10, 10, 10, 41, 12, 10]}, "b": {"tokens": [70, 30, 10]}}
        labels = {
            "a": np.array([0, 0, 0, 0, 1, 0], dtype=bool),
            "b": np.array([1, 0, 0], dtype=bool),
        }
        scores = {k: {"flat": np.zeros(len(v))} for k, v in labels.items()}
        result = oof.single_table(list(rows), rows, scores, labels, ["flat"], ["flat"])["flat"]
        self.assertEqual(result["n"], 2)
        self.assertEqual(result["nonlong"]["n"], 1)
        self.assertAlmostEqual(result["hit5"], (5 / 6 + 1) / 2)
        self.assertAlmostEqual(result["nonlong"]["lift3"], 1)
        self.assertEqual(result["q"]["hit5"], 1)


class Stage4ApiTests(unittest.TestCase):
    def test_responses_json_marker_and_manuscript_only_payload(self):
        import json
        from scripts import stage4_llm

        packet = {"sentences": [["s1", "b1", "The method needs a comparison."]], "captions": []}
        response = {
            "status": "completed",
            "model": stage4_llm.MODEL,
            "usage": {},
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": '{"s1":[1,0,2]}'}],
                }
            ],
        }
        with patch.object(stage4_llm, "api", return_value=response) as api:
            record = stage4_llm.score("unit-test-only", "fixture", packet)
        request = api.call_args.args[2]
        marker, encoded = request["input"].split("\n", 1)
        self.assertIn("json", marker.lower())
        self.assertEqual(json.loads(encoded), packet)
        self.assertEqual(request["instructions"], sem.LLM_PROMPT)
        self.assertEqual(request["text"]["format"]["schema"]["required"], ["s1"])
        self.assertTrue(request["text"]["format"]["strict"])
        self.assertIs(request["store"], False)
        self.assertEqual(record["scores"], [["s1", 1, 0, 2]])
