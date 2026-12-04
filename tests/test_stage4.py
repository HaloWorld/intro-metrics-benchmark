import copy
import unittest
from unittest.mock import patch

import numpy as np

from pipeline import backtest_stats as stats, sentence_alpha as alpha, sentence_semantics as sem, sources


class Stage4Tests(unittest.TestCase):
    def test_sparse_residual_ranks_require_five_raw_nonmodal_papers(self):
        rows = [dict(area="A", year=2023, route="pdf", factors={"words": 400 + i, "rare": int(i == 124)},
                     targets={"critic": i % 3 == 0}) for i in range(126)]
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
        record = dict(doc_id=ir["doc_id"], input_sha256=sem.digest([sem.LLM_PROMPT, packet]),
                      scores=[[s["sid"], 1, 2, 3] for s in sentences])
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
        with patch.object(sem, "embeddings", return_value=np.array([[1, 0], [1, 0], [0, 1]])), patch.object(sem, "probabilities", side_effect=probs):
            _, scores = sem.semantic_values(s, ["1", "0", ""], {"b"})
        np.testing.assert_allclose(scores[2, :5], [1, 1, 1, 0, 0])
        np.testing.assert_allclose(scores[0, 3:5], [0.3, 0.2])
