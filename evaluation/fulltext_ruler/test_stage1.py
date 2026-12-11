"""Regression tests for the actual Stage 1 entry points, never requiring a network."""

import copy
from decimal import Decimal
import unittest
from unittest.mock import patch
from .stage1.bootstrap import environment

environment()
from .retrieval import exclude
from .stage1.common import OUT, RUN, read, wire
from .stage1.billing import cost, enforce_limit, quote_cost, text_projection
from .stage1.protocol import (
    ARMS,
    AXES,
    DIMS,
    body_ids,
    catalog,
    check_answer,
    citation_diagnostics,
    resolve_slots,
)
from .stage1.experiment import bind_slots, build
from .stage1.dispatch import launch, provider_input, reserve
from .stage1.evaluation import fold_map, oof, stability, single_auc
from .stage1.cohorts import validate_cohorts, apply_type_readings, stability as draw_stability
from .stage1.literature import month_bounds, make_card, posthoc
from .stage1.literature_audit import draw
from .engineering import tokenizer

CUT = "2022-09-29T11:59:00Z"
EARLY = "2020-01-01T00:00:00Z"
FAM = [
    {
        "ids": ["arxiv:2208.12345"],
        "title": "Separating anonymous families of compact examples",
        "abstract": "A placeholder for a separate academic work and target family.",
    }
]
DOC = {
    "ids": ["arxiv:1801.12345"],
    "title": "Recovering missing sequences",
    "abstract": "We consider how to interpolate an incomplete time series.",
    "version_public_upper": "2019-01-01T00:00:00Z",
    "archived_version_verified": True,
    "outgoing_refs_resolved": False,
}
P = {"blind_id": "fixture", "edition": "ICLR-2023", "stability": True}
PKT = {
    "intro": [
        {
            "id": "I001",
            "text": "We introduce an estimator for complete samples. We demonstrate a clear improvement over earlier bounds. We prove a rigorous upper bound for the risk.",
        }
    ],
    "blocks": [
        {"id": "B0001", "kind": "heading", "text": "1 Introduction", "figures": []},
        {
            "id": "B0002",
            "kind": "paragraph",
            "text": "Introductory background is deliberately isolated.",
            "figures": [],
        },
        {"id": "B0003", "kind": "paragraph", "text": "2\nEXPERIMENTS", "figures": []},
        {
            "id": "B0004",
            "kind": "paragraph",
            "text": "The estimator achieved a smaller error in independent trials.",
            "figures": [],
        },
        {"id": "B0005", "kind": "heading", "text": "References", "figures": []},
        {
            "id": "B0006",
            "kind": "paragraph",
            "text": "This bibliography entry is not scientific evidence.",
            "figures": [],
        },
    ],
}
EVID = {"block_id": "B0004", "quote": "a smaller error in independent trials"}
CARD = {
    "prior_work_id": "Wabc",
    "title": "Earlier analysis",
    "abstract": "An early test of prediction error.",
    "public_month": "2019-11",
    "public_upper_utc": EARLY,
    "matched_terms": ["prediction error"],
    "source_blocks": ["B0004"],
}


def answer(arm):
    result = {
        "dimensions": {
            k: {"score": 6, "reason": "supported in the trial", "evidence": EVID.copy()} for k in DIMS
        },
        "overall": 7,
    }
    if arm in ("B", "D"):
        result["risks"] = {
            k: {"level": "minor", "finding": "scope is limited", "evidence": EVID.copy()} for k in AXES
        }
    if arm in ("C", "D"):
        result["prior_comparisons"] = [
            {
                "prior_work_id": "Wabc",
                "comparison": "comparison addresses the same population",
                "evidence": EVID.copy(),
            }
        ]
    return {"status": "scored", "result": result}


class Cutoff(unittest.TestCase):
    def test_queries_are_independent_of_a_later_cohort(self):
        import tempfile
        from pathlib import Path
        from .stage1 import literature
        from .stage1.common import write

        texts = {"now": "policy gradient and sparse recovery", "later": "policy gradient " * 20}
        meta = {
            k: {"meta": {"author": "Placeholder Surname", "title": "Unrelated anonymous title"}}
            for k in texts
        }
        with tempfile.TemporaryDirectory(dir=RUN) as td:
            root = Path(td)
            for k, s in texts.items():
                write(
                    root / "packets" / (k + ".json"),
                    {
                        "intro": [{"id": "I001", "text": s}],
                        "blocks": [{"id": "B0001", "kind": "paragraph", "text": s}],
                    },
                )
            with (
                patch.object(literature, "OUT", root),
                patch.object(literature, "anonymous_inputs", return_value=meta),
            ):
                first = {"blind_id": "now", "deadline": CUT}
                write(root / "cohorts.lock.json", {"papers": [first]})
                a = literature.queries()["now"]
                write(
                    root / "cohorts.lock.json",
                    {"papers": [first, {"blind_id": "later", "deadline": "2024-10-02T11:59:00Z"}]},
                )
                self.assertEqual(a, literature.queries()["now"])

    def test_secondary_phrase_alone_does_not_fill_card_quota(self):
        from .stage1.literature import rank_priors

        q = {"terms": ["language model", "search algorithm"]}
        intro = [{"text": "language model decoding decoding tokenization tokenization"}]

        def item(a, t, m):
            return {"arxiv_id": a, "title": t, "abstract": t, "matched_terms": [m]}

        good = item("1", "language model decoding", "language model")
        distant = item("2", "quantum search algorithm", "search algorithm")
        ranked, dropped, _ = rank_priors(q, intro, [good, distant])
        self.assertEqual([r["arxiv_id"] for r in ranked], ["1"])
        self.assertEqual(dropped, {"2"})

    def test_old_without_refs(self):
        self.assertIsNone(exclude(DOC, FAM, CUT, EARLY))

    def test_reordered_same_title_rejected_before_ranking(self):
        target = [
            {
                "ids": ["forum:x"],
                "title": "Gradient Networks for Training Stable Graph Models",
                "abstract": "A different description of the submission.",
            }
        ]
        candidate = {
            "id": "1801.99999",
            "title": "Models Graph Stable Training for Networks Gradient",
            "abstract": "We investigate a distinct experimental setting.",
        }
        card, reason = make_card(
            "blind",
            candidate,
            {"cutoff": CUT, "terms": []},
            {"family": target, "earliest_lower_bound": EARLY},
            [],
        )
        self.assertIsNone(card)
        self.assertEqual(reason, "same_work_or_near_duplicate")

    def test_known_citation_even_before_earliest(self):
        self.assertEqual(
            exclude(DOC | {"outgoing_refs": [{"ids": FAM[0]["ids"]}]}, FAM, CUT, EARLY), "cites_target"
        )

    def test_equal_earliest_requires_complete_references(self):
        item = DOC | {"version_public_upper": EARLY}
        self.assertEqual(exclude(item, FAM, CUT, EARLY), "unresolved_references")
        self.assertIsNone(
            exclude(item | {"outgoing_refs_resolved": True, "outgoing_refs": []}, FAM, CUT, EARLY)
        )

    def test_unknown_interval_reference_denied(self):
        item = DOC | {
            "version_public_upper": EARLY,
            "outgoing_refs_resolved": True,
            "outgoing_refs": [{}],
        }
        self.assertEqual(exclude(item, FAM, CUT, EARLY), "unresolved_references")

    def test_equality_at_cutoff_and_unknown_version(self):
        for change in (
            {"version_public_upper": CUT},
            {"archived_version_verified": False},
            {"version_public_upper": "2022"},
        ):
            self.assertEqual(exclude(DOC | change, FAM, CUT, EARLY), "version_or_time_unproven")

    def test_renamed_same_abstract(self):
        self.assertEqual(
            exclude(DOC | {"abstract": FAM[0]["abstract"]}, FAM, CUT, EARLY),
            "same_work_or_near_duplicate",
        )

    def test_title_quarantine(self):
        self.assertEqual(
            exclude(DOC | {"title": "Separating distinct families of compact examples"}, FAM, CUT, EARLY),
            "ambiguous_work_identity",
        )

    def test_public_upper_and_post_decision(self):
        self.assertEqual(str(month_bounds("2112.01234")[1].date()), "2022-01-02")
        self.assertTrue(posthoc("Accepted at a meeting"))

    def test_audit_strata(self):
        g = [
            {
                "blind_id": str(i),
                "cohort": "pdf" if i % 3 == 0 else "main",
                "tier": "Reject" if i % 2 else "Poster",
            }
            for i in range(55)
        ]
        f = {
            str(i): {"preprint_status": "verified_prior" if i % 5 else "none_located"} for i in range(55)
        }
        c = {p["blind_id"]: [] for p in g}
        x = draw(g, f, c)
        self.assertEqual(len(set(x)), 24)
        self.assertEqual(x, draw(list(reversed(g)), f, c))
        self.assertEqual(len({f[k]["preprint_status"] for k in x}), 2)


class Evidence(unittest.TestCase):
    def test_every_arm_and_recognized(self):
        for arm in ARMS:
            self.assertEqual(check_answer(arm, answer(arm), PKT, [CARD]), "scored")
            self.assertEqual(
                check_answer(arm, {"status": "recognized", "result": None}, PKT, [CARD]), "recognized"
            )
        self.assertEqual(
            check_answer("A", answer("A") | {"status": "recognized"}, PKT, []), "contradictory_abstention"
        )

    def test_block_and_exact_unique_text(self):
        for anchor in (EVID | {"block_id": "B9123"}, EVID | {"quote": EVID["quote"].upper()}):
            a = answer("A")
            a["result"]["dimensions"]["clarity"]["evidence"] = anchor
            self.assertEqual(check_answer("A", a, PKT, []), "scored")
            self.assertFalse(citation_diagnostics("A", a, PKT, [])["all_block_exact"])
        pkt = copy.deepcopy(PKT)
        pkt["blocks"][3]["text"] += " " + EVID["quote"]
        self.assertFalse(citation_diagnostics("A", answer("A"), pkt, [])["strict"])
        pkt = copy.deepcopy(PKT)
        pkt["blocks"].append({"id": "B0099", "kind": "paragraph", "text": EVID["quote"], "figures": []})
        d = citation_diagnostics("A", answer("A"), pkt, [])
        self.assertTrue(d["strict"])
        self.assertFalse(d["quotes"][0]["global_unique"])

    def test_only_body_counts(self):
        self.assertEqual(set(body_ids(PKT["blocks"])), {"B0003", "B0004"})
        a = answer("B")
        a["result"]["risks"]["rigor"]["evidence"] = {
            "block_id": "B0006",
            "quote": "This bibliography entry",
        }
        self.assertEqual(check_answer("B", a, PKT, []), "scored")
        d = citation_diagnostics("B", a, PKT, [])
        self.assertTrue(d["all_block_exact"])
        self.assertFalse(d["strict"])

    def test_cross_paper_prior_and_missing_context(self):
        self.assertEqual(check_answer("D", answer("D"), PKT, []), "foreign_prior_work_id")
        self.assertEqual(check_answer("C", {"status": "no_prior", "result": None}, PKT, []), "no_prior")

    def test_seven_dimensions_and_direct_scale(self):
        a = answer("A")
        del a["result"]["dimensions"]["clarity"]
        self.assertEqual(check_answer("A", a, PKT, []), "schema")
        a = answer("A")
        a["result"]["overall"] = 11
        self.assertEqual(check_answer("A", a, PKT, []), "schema")

    def test_selectors_resolved_with_abstentions(self):
        cat = catalog(PKT["intro"])

        def resp(a, b, c):
            return {"status": "scored", "slots": dict(first=a, second=b, third=c)}

        self.assertEqual(resolve_slots(resp("02", "01", "00"), cat), ["02", "01", "00"])
        for a in (
            resp("23", "00", "00"),
            resp("00", "01", "00"),
            resp("02", "02", "00"),
            resp("00", "00", "00"),
        ):
            with self.assertRaises(ValueError):
                resolve_slots(a, cat)
        self.assertIsNone(resolve_slots(resp("00", "00", "00") | {"status": "recognized"}, cat))

    def test_controlled_requests_and_r2(self):
        rs = list(
            build(
                P,
                PKT,
                [CARD],
                "We study examples. Results support the claim.",
                [],
                [{"type": "input_text", "text": "same BODY"}],
            )
        )
        self.assertEqual(len(rs), 11)
        self.assertEqual(len({r[2]["custom_id"] for r in rs}), 11)
        for arm, rep, r, dep in rs:
            self.assertEqual(r["body"]["model"], "gpt-6.2-sol")
            self.assertEqual(r["body"]["reasoning"]["effort"], "medium")
            self.assertNotIn("ICLR", wire(r["body"]["input"][1]))
            if arm in ARMS:
                self.assertEqual(r["body"]["input"][1]["content"][-1]["text"], "same BODY")
            if arm in ("B", "D"):
                self.assertEqual(dep, "fixture-claims-" + rep)
            if arm in ("C", "D"):
                self.assertIn("Wabc", wire(r["body"]["input"][1]))
        rr = [r for a, rep, r, d in rs if a == "B" and rep == "r2"][0]
        t = tokenizer()
        num = t(text_projection(rr["body"]))
        for slot in range(100):
            bind_slots(rr, [f"{slot:02}", "15", "00"])
            self.assertEqual(num, t(text_projection(rr["body"])))
        warm = list(
            build(
                P,
                PKT,
                [CARD],
                "A sentence.",
                [{"block": "I001", "quote": "We introduce an estimator for complete samples."}],
                [],
            )
        )
        self.assertTrue(any(a == "claims" and rep == "r1" for a, rep, _, _ in warm))
        self.assertTrue(any(a == "claims" and rep == "r2" for a, rep, _, _ in warm))


class Design(unittest.TestCase):
    def group(self):
        return [
            dict(
                blind_id=str(i),
                family=str(i),
                edition="ICLR-2023",
                type="theory" if i % 3 else "method",
                tier="Reject" if i % 2 else "Poster",
                ratings=[i % 7 + 1, (i + 1) % 7 + 1],
                stability=True,
            )
            for i in range(35)
        ]

    def test_holdout_label_cannot_enter_own_oof_prediction(self):
        g = self.group()
        vec = {p["blind_id"]: [int(p["blind_id"]) % 5 + 1] * 7 for p in g}
        a, b, train = oof(g, vec, vec)
        changed = copy.deepcopy(g)
        changed[0]["ratings"] = [1000, 1000]
        aa, bb, _ = oof(changed, vec, vec)
        self.assertEqual(a["0"], aa["0"])
        self.assertEqual(b["0"], bb["0"])
        for r in train.values():
            self.assertFalse(set(r["train_ids"]) & set(r["held_out_ids"]))
        self.assertEqual(set(fold_map(g).values()), set(range(5)))
        self.assertEqual(a, b)

    def test_duplicate_family_rejected(self):
        g = self.group()
        g[1]["family"] = g[0]["family"]
        with self.assertRaises(ValueError):
            fold_map(g)

    def test_stability_and_uniform_single_vote(self):
        g = self.group()
        first = {p["blind_id"]: float(i) for i, p in enumerate(g)}
        self.assertEqual(stability(g, first, first)["rho"]["value"], 1)
        a = g[:2]
        a[0]["ratings"] = [3, 3]
        a[1]["ratings"] = [2, 4, 4]
        self.assertAlmostEqual(single_auc(a)["pooled_within_edition"]["value"], 1 / 3)

    def test_source_cohort_and_permanent_exclusions(self):
        s = read(OUT / "cohorts.lock.json")
        p = s["papers"]
        main = [v for v in p if v["cohort"] == "main"]
        pdf = [v for v in p if v["cohort"] == "pdf"]
        stab = [v for v in p if v["stability"]]
        validate_cohorts(main, pdf, stab)
        self.assertFalse(set(s["unresolved_pdf_quarantine"]) & {v["blind_id"] for v in p})
        with self.assertRaises(ValueError):
            validate_cohorts(main, [*pdf, main[0]], stab)
        with self.assertRaises(ValueError):
            validate_cohorts([main[0] | {"role": "confirmation"}, *main[1:]], pdf, stab)
        with self.assertRaises(ValueError):
            validate_cohorts([main[0] | {"t_clearance": None}, *main[1:]], pdf, stab)

    def test_blind_type_reading_rejects_outcome_and_unbound_quote(self):
        notes = read(OUT / "audit/type-adjudication.json")
        k, sample = next(iter(notes.items()))
        one = [{"blind_id": k, "type": "unclear"}]
        provisional = {k: {"type_from_blind_body": "unclear"}}
        apply_type_readings(one, provisional, {k: sample})
        self.assertEqual(one[0]["type"], sample["type"])
        for change in ({"tier": "Reject"}, {"quote": "changed"}, {"block_id": "unknown"}):
            with self.assertRaises(ValueError):
                apply_type_readings(one, provisional, {k: sample | change})

    def test_stability_keeps_small_resource_strata(self):
        group = [
            {"blind_id": f"{decision}{kind}{i}", "tier": decision, "type": kind}
            for decision in ("Poster", "Reject")
            for kind, n in zip(("method", "theory", "empirical", "resource"), (36, 8, 5, 1))
            for i in range(n)
        ]
        d = draw_stability(group)
        self.assertEqual(len(d), 40)
        self.assertEqual(sum(p["type"] == "resource" for p in d), 2)
        self.assertEqual(d, draw_stability(list(reversed(group))))


class Budget(unittest.TestCase):
    def test_boundary_hard_stop(self):
        self.assertEqual(enforce_limit(["64.999999"]), Decimal("64.999999"))
        for args in (["65"], ["64", ".999", "0.001"], ["65.01"], ["70", "-10"], ["NaN"]):
            with self.assertRaises(ValueError):
                enforce_limit(args)

    def test_reservation_retry_and_unreconciled_cost(self):
        ledger = reserve({}, {"a": "40"})
        self.assertEqual(reserve(ledger, {"a": "40"}), ledger)
        with self.assertRaises(ValueError):
            reserve(ledger, {"b": "25"})
        with self.assertRaises(ValueError):
            reserve(ledger, {"a": "39"})
        ledger["a"]["spent"] = "39"
        self.assertIn("b", reserve(ledger, {"b": "25"}))

    def test_long_price_and_all_cache_write(self):
        self.assertEqual(cost(272000, 100), Decimal("0.3405"))
        self.assertEqual(cost(272001, 100), Decimal("0.6807525"))
        self.assertLess(cost(1000, 5, cache_write=0, cached=1000), cost(1000, 5))

    def test_no_inference_by_default(self):
        with (
            patch(launch.__module__ + ".read", return_value={"expected_usd": "0"}),
            patch("publication_review.batch.request", side_effect=AssertionError),
        ):
            self.assertEqual(launch()["expected_usd"], "0")
            with self.assertRaises(PermissionError):
                launch(execute=True)

    def test_invalid_provider_count_fails_closed(self):
        row = list(build(P, PKT, [], "An introduction.", [], []))[0][2]
        with self.assertRaises(ValueError):
            provider_input(row["body"], lambda *args: {"input_tokens": False})

    def test_offline_transport_binds_real_dependency_once(self):
        self._exercise_transport("normal")

    def test_entire_plan_over_budget_blocks_first_upload(self):
        self._exercise_transport("full_over_cap")

    def test_one_missing_count_blocks_first_upload(self):
        self._exercise_transport("missing_count")

    def test_rebound_input_count_blocks_scoring_upload(self):
        self._exercise_transport("bound_over_cap")

    def test_unexpected_usage_stops_following_upload_and_resume(self):
        self._exercise_transport("overspend")

    def test_calibrated_and_one_patch_pressure_include_full_output(self):
        row = list(build(P, PKT, [], "An introduction.", [], []))[0][2]
        b = quote_cost(
            row["body"],
            [(160, 160)],
            tokenizer(),
            {"median_residual_per_16px_patch": 0.2, "reserve_per_patch": 0.6},
            10,
        )
        self.assertEqual(b["visual_reserve"], 60 + 256)
        self.assertEqual(
            Decimal(b["upper_usd"]), cost(b["text_o200k"] + 60 + 256 + 512, b["max_output_tokens"])
        )
        self.assertEqual(
            Decimal(b["one_patch_stress_usd"]),
            cost(b["text_o200k"] + 100 + 256 + 512, b["max_output_tokens"]),
        )

    def _exercise_transport(self, scenario):
        import gzip, sys, tempfile
        from pathlib import Path
        from .stage1.common import sha, write
        from .data import digest

        module = sys.modules[launch.__module__]
        enc = tokenizer()
        with tempfile.TemporaryDirectory(dir=RUN) as temp:
            root = Path(temp)
            write(root / "packets/fixture.json", PKT)
            write(root / "cohorts.lock.json", {"papers": []})
            write(root / "cards.json", [])
            write(
                root / "audit/retrieval.json",
                {
                    "observed_leaks": 0,
                    "unresolved": 0,
                    "paper_count": 20,
                    "cards_sha256": digest(root / "cards.json"),
                },
            )
            manifest = {}
            sent = []
            events = []
            for arm, rep, row, dep in build(P, PKT, [CARD], "We test a fixture.", [], []):
                if arm not in ("claims", "B") or rep != "r1":
                    continue
                cid = row["custom_id"]
                raw = (wire(row) + "\n").encode()
                name = cid + ".gz"
                cap = row["body"]["max_output_tokens"]
                write(root / name, gzip.compress(raw), raw=True)
                manifest[cid] = {
                    "blind_id": "fixture",
                    "arm": arm,
                    "round": rep,
                    "sha256": sha(raw),
                    "path": name,
                    "dependency": dep,
                    "bytes": len(raw),
                    "upper_usd": str(cost(12000, cap)),
                    "upper_input": 12000,
                    "max_output_tokens": cap,
                    "text_o200k": enc(text_projection(row["body"])),
                }
            write(root / "request-manifest.json", manifest)
            write(
                root / "billing.json",
                {
                    "manifest_sha256": digest(root / "request-manifest.json"),
                    "cards_sha256": digest(root / "cards.json"),
                    "cohort_sha256": digest(root / "cohorts.lock.json"),
                },
            )

            def batch_run(records, cache):
                events.append("upload")
                result = {}
                for r in records:
                    cid = r["custom_id"]
                    sent.append(cid)
                    if "-claims-" in cid:
                        ans = {
                            "status": "scored",
                            "slots": {"first": "02", "second": "00", "third": "00"},
                        }
                    else:
                        self.assertIn('["02","00","00"]', r["body"]["input"][1]["content"][1]["text"])
                        ans = answer("B")
                    result[cid] = {
                        "fingerprint": cid,
                        "route": "Batch",
                        "model": "gpt-6.2-sol",
                        "response_id": "fixture-response-" + cid,
                        "status": "completed",
                        "answer": ans,
                        "usage": {
                            "input_tokens": 20,
                            "output_tokens": 5000 if scenario == "overspend" else 9,
                            "cache_write_tokens": 20,
                            "cached_input_tokens": 0,
                        },
                    }
                return result

            def count_request(method, path, data):
                self.assertEqual((method, path), ("POST", "responses/input_tokens"))
                events.append("count")
                nth = events.count("count")
                if scenario == "missing_count" and nth == 2:
                    return {"object": "error"}
                expensive = (scenario == "full_over_cap" and nth == 2) or (
                    scenario == "bound_over_cap" and nth == 3
                )
                return {
                    "object": "response.input_tokens",
                    "input_tokens": 26_000_000 if expensive else 20,
                }

            with (
                patch.object(module, "OUT", root),
                patch.object(module, "require_ready"),
                patch.object(module, "select_canary", return_value=["fixture-B-r1"]),
                patch.object(module, "canary_gate", return_value={"pass": True}),
                patch(
                    "publication_review.batch.request",
                    side_effect=count_request,
                ),
                patch("publication_review.batch.run", side_effect=batch_run),
            ):
                if scenario != "normal":
                    with self.assertRaises(ValueError):
                        launch(execute=True, authorized=True)
                    self.assertEqual(
                        sent, ["fixture-claims-r1"] if scenario in ("bound_over_cap", "overspend") else []
                    )
                    if scenario == "overspend":
                        self.assertTrue((root / "receipts/fuse.json").is_file())
                        with self.assertRaises(ValueError):
                            launch(execute=True, authorized=True)
                    return
                ledger = launch(execute=True, authorized=True)
                self.assertEqual(len(ledger), 2)
                self.assertEqual(launch(execute=True, authorized=True), ledger)
            self.assertEqual(events, ["count", "count", "upload", "count", "upload"])
            self.assertEqual(
                set(read(root / "receipts/full-input-preflight.json")["requests"]), set(manifest)
            )
            self.assertEqual(sent, ["fixture-claims-r1", "fixture-B-r1"])
            r = read(root / "receipts/fixture-B-r1.json")
            self.assertNotEqual(r["template_sha256"], r["sent_sha256"])
            self.assertTrue(all(v["spent"] is not None for v in ledger.values()))
