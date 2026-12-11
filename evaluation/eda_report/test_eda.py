"""Boundary, numerical and paired-receipt regression checks. No network or file mutations."""

import sys
import unittest

from .guard import DEPS, ROOT, allowed

sys.path.insert(0, str(DEPS))
import numpy as np
from .data import Paper, load, whitelisted
from .analysis import transitions, case_sets
from .stats import concord, corr, distance, hierarchy, kmeans, partial, pca, ranks, silhouette, wilson


class Boundaries(unittest.TestCase):
    def test_filter_precedes_decoding_both_layouts(self):
        blind = "a" * 24
        other = "b" * 24
        seen = []
        bad = b'{"blind_id":"' + other.encode() + b'", deliberately not JSON}'
        head = b'{"blind_id":"' + blind.encode() + b'","edition":"E","x":"' + b"q" * 800 + b'"}'
        tail = b'{"edition":"E","x":"' + b"q" * 800 + b'","blind_id":"' + blind.encode() + b'"}'
        import json

        def decode(line):
            self.assertNotIn(other.encode(), line)
            seen.append(line)
            return json.loads(line)

        self.assertEqual(len(list(whitelisted([bad, head, tail], {blind: "E"}, decode))), 2)
        self.assertEqual(seen, [head, tail])
        with self.assertRaises(ValueError):
            list(whitelisted([b'{"unexpected":true}'], {blind: "E"}, decode))

    def test_path_policy_without_opening_any_file(self):
        self.assertFalse(allowed(ROOT / "local/unlisted/synthetic"))
        self.assertFalse(allowed(ROOT / "local/reliability-audit-v1/papers.json", True))
        self.assertFalse(allowed(ROOT / ".venv/synthetic", True))
        self.assertTrue(allowed(ROOT / "local/eda-report/figures/test.svg", True))


class Maths(unittest.TestCase):
    def test_ties_bounds(self):
        np.testing.assert_equal(ranks([2, 1, 2]), [2.5, 1, 2.5])
        a = concord([2, 2, np.nan, 1], [1, 0, 1, 0], ["e"] * 4)
        np.testing.assert_allclose(a, [0.75, 2, 4, 0.375, 0.875])
        self.assertTrue(np.isnan(corr([1] * 4, [1, 2, 3, 4])))
        self.assertLess(wilson(3, 8)[0], 3 / 8)

    def test_clusters_and_pca(self):
        x = np.array([[0.0, 0.0], [0.0, 1.0], [8.0, 8.0], [8.0, 9.0]])
        dist = distance(x)
        for lab in [hierarchy(dist, "ward", [2])[1][2], kmeans(x, 2, 5)]:
            self.assertEqual(lab[0], lab[1])
            self.assertNotEqual(lab[0], lab[2])
            self.assertGreater(silhouette(dist, lab), 0.8)
        pc = pca(np.column_stack((x[:, 0], x[:, 0], np.ones(4))), perms=5)
        self.assertAlmostEqual(pc["ratio"][0], 1)
        self.assertTrue(np.isnan(pc["loads"][-1]).all())
        y = np.arange(10.0)
        control = np.array([0, 1] * 5)
        r = partial(np.column_stack([y, control]), y, ["E"] * 10)
        self.assertAlmostEqual(r[0][0], 1)


class Receipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ps, cls.aux = load()

    def test_joins_and_counts(self):
        p = self.ps
        self.assertEqual((len(p), sum(len(q.notes) for q in p)), (320, 594))
        self.assertFalse(any(q.notes for q in p if q.corpus != "screen"))
        self.assertEqual(sum(len(q.good) for q in p), 774)
        self.assertEqual(sum(bool(q.pair()) and len(q.vgood) == 2 for q in p), 51)
        self.assertEqual(sum(n.get("rating") is not None for q in p for n in q.notes), 594)

    def test_inclusive_score_band_and_tied_totals(self):
        paper = Paper("synthetic", "screen", "Poster", "method", "test", "fixture", 0, 0, False)
        paper.runs = {
            str(i): {"status": "valid", "total": total} for i, total in enumerate([8.5, 9.5, 9])
        }
        self.assertEqual([r["total"] for r in paper.good], [8.5, 9.5, 9])
        self.assertEqual(paper.score, 9)
        self.assertEqual(sum(7 <= p.score <= 9 for p in self.ps), 172)

    def test_transitions_and_extremes(self):
        for flag, n in [(False, 287), (True, 646)]:
            t = transitions(self.ps, flag)
            np.testing.assert_equal(t["counts"].sum((1, 2)), np.full(4, n))
            grid = np.abs(np.arange(9)[:, None] - np.arange(9))
            np.testing.assert_equal((t["counts"] * grid).sum((1, 2)), t["cross"].sum(1))
        sets, _, shifts, partners = case_sets(self.ps)
        self.assertTrue(all(q.tier == "Reject" and q.score >= 8.5 for q in sets[0]))
        self.assertTrue(
            all(q.tier in ("Poster", "Spotlight", "Oral") and q.score < 6.5 for q in sets[1])
        )
        for q in sets[3]:
            _, a, b, _, _ = shifts[q.id]
            _, c, d = partners[q.id]
            self.assertLess((a - c) * (b - d), 0)


if __name__ == "__main__":
    unittest.main()
