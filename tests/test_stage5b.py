from contextlib import ExitStack
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from scipy.special import expit

from pipeline import sentence_oof as oof, sources
from scripts import audit_stage5b as audit


class Stage5BAuditTests(unittest.TestCase):
    def test_negative_correlates_and_nonnegative_logit(self):
        x = np.array([[0.2, 90, 85], [0.8, 12, 4], [0.4, 76, 48], [0.7, 8, 9]])
        d = dict(x=x, y=np.array([False, True, False, True]))
        free, bounded = audit.fit_logit([d]), audit.fit_logit([d], nonnegative=True)
        self.assertTrue(all(v < 0 for v in free["beta"][1:]))
        self.assertGreater(bounded["beta"][0], 0)
        np.testing.assert_allclose(bounded["beta"][1:], [0, 0], atol=1e-10)
        for fit in (free, bounded):
            z = (x - fit["mean"]) / fit["scale"]
            np.testing.assert_allclose(
                z @ fit["beta"] + fit["intercept"],
                x @ fit["raw_beta"] + fit["raw_intercept"],
            )
        ref = oof.predict([d], [d], [0, 1, 2])["logit"][0]
        np.testing.assert_allclose(
            expit(x @ free["raw_beta"] + free["raw_intercept"]), ref
        )

    def test_cascades_count_sentences_and_papers_separately(self):
        def candidate(pool):
            return dict(
                arms={k: "a" for k in (audit.C, audit.LOGIT, *audit.POSITIVE)},
                ir3=["a", "b", "c"],
                pool=pool,
            )

        yes = dict(verdict="needs_qualification", severity=61)
        no = dict(verdict="supported_by_body", severity=20)
        selected = {
            "a1": candidate({"a": yes, "b": dict(yes, severity=75)}),
            "a2": candidate({"a": no, "b": yes}),
            "a3": candidate({"a": no}),
        }
        judged = {
            (k, s): dict(useful=v)
            for k, entries in {
                "a1": {"a": True, "b": False},
                "a2": {"a": False, "b": True},
                "a3": {"a": True},
            }.items()
            for s, v in entries.items()
        }
        alerts = audit.summarize(list(selected), selected, judged)["alerts"]
        self.assertEqual(
            [alerts["ir3_adverse60"][n] for n in ("hits", "n", "papers", "abstained")],
            [2, 3, 2, 1],
        )
        self.assertEqual(alerts["ir3_adverse60"]["covered_papers_with_hit"]["hits"], 2)
        self.assertEqual(alerts["c1_adverse60"]["n"], 1)
        self.assertEqual(alerts["all75"]["hits"], 0)
        self.assertIsNone(alerts["verify_top1_75"]["precision"])
        smaller = audit.summarize(["a1", "a3"], selected, judged)["alerts"]["all60"]
        self.assertEqual(
            (smaller["hits"], smaller["n"], smaller["coverage"], smaller["abstention"]),
            (1, 2, 0.5, 0.5),
        )

    def test_published_judgments_and_both_registered_denominators(self):
        old = audit.old_report()
        report = sources.read(audit.REPORT)
        self.assertEqual(report["frozen_judgments"], old["dev_audit"]["judgments"])
        frozen = audit.frozen_labels(old)
        new = {(p["doc_id"], p["sid"]): p for p in report["new_judgments"]}
        self.assertEqual(
            (len(frozen), len(new), len(frozen.keys() & new.keys())), (45, 49, 0)
        )
        judged = {**frozen, **new}
        groups = report["subsets"]
        self.assertEqual(
            set(groups["all30"]) - set(groups["clean22"]),
            set(old["protocol"]["archived_metadata_inputs"]["dev"]),
        )
        self.assertNotEqual(set(groups["clean22"]), set(groups["new22"]))
        for name, ids in groups.items():
            stat = report["dev"][name]
            self.assertEqual(stat["n_papers"], len(ids))
            for rule, v in stat["alerts"].items():
                active = {
                    k: report["papers"][k]["triggers"][rule]
                    for k in ids
                    if report["papers"][k]["triggers"][rule]
                }
                self.assertEqual(
                    v["hits"],
                    sum(judged[k, s]["useful"] for k, ss in active.items() for s in ss),
                )
                self.assertEqual(v["n"], sum(map(len, active.values())))
                self.assertEqual(
                    (v["papers"], v["abstained"]), (len(active), len(ids) - len(active))
                )
                self.assertAlmostEqual(v["coverage"], len(active) / len(ids), places=6)
        self.assertEqual(report["dev"]["all30"]["alerts"]["all60"]["n"], 25)
        self.assertEqual(report["dev"]["all30"]["alerts"]["all75"]["n"], 7)

    @unittest.skipUnless(
        audit.RAW.is_file() and audit.VERIFIED.is_file(),
        "local frozen Stage 5 corpus required",
    )
    def test_all_phases_replay_offline_with_strictly_blinded_packets(self):
        published = audit.REPORT
        original = audit.stage5.REPORT.read_bytes()
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            tmp = Path(tmp)

            def no_network(*args, **kwargs):
                self.fail("offline audit attempted to contact a service")

            stack.enter_context(patch.object(socket.socket, "connect", no_network))
            stack.enter_context(patch.object(socket, "getaddrinfo", no_network))
            stack.enter_context(
                patch.object(audit.stage5.scoring, "collect", no_network)
            )
            stack.enter_context(
                patch.object(audit.stage5.scoring, "call_api", no_network)
            )
            for name in ("BLIND", "FORENSICS", "REPORT"):
                stack.enter_context(
                    patch.object(audit, name, tmp / getattr(audit, name).name)
                )
            for args in (["forensics"], ["blind"], ["record", str(published)]):
                with patch.object(sys, "argv", ["audit_stage5b.py", *args]):
                    audit.main()
            packets = sources.rows(audit.BLIND)
            self.assertTrue(all(set(p) == audit.FIELDS for p in packets))
            self.assertEqual(len(packets), 49)
            result = sources.read(audit.REPORT)
            used = set()
            raw = {p["doc_id"]: p["verified"] for p in sources.rows(audit.VERIFIED)}
            for k, p in result["papers"].items():
                all60 = {s for s, v in raw[k].items() if v["severity"] >= 60}
                self.assertEqual(set(p["triggers"]["all60"]), all60)
                used.update(
                    (k, s) for s in all60 | {p["arms"][a] for a in audit.POSITIVE}
                )
            new = {(p["doc_id"], p["sid"]) for p in packets}
            old = audit.frozen_labels(audit.old_report()).keys()
            self.assertEqual(new, used - old)
            self.assertEqual((len(used), len(used & old)), (80, 31))
            self.assertEqual(result, sources.read(published))
            self.assertEqual(audit.stage5.REPORT.read_bytes(), original)
            with self.assertRaisesRegex(ValueError, "unexpected blind packet fields"):
                audit.validate_notes([{**packets[0], "severity": 60}], [])
            altered = sources.read(published)["new_judgments"]
            altered[0]["useful"] = not altered[0]["useful"]
            wrong = tmp / "altered.json"
            wrong.write_text(json.dumps(altered))
            with self.assertRaisesRegex(ValueError, "sealed new judgments"):
                audit.record(audit.cached_inputs(), wrong)
