import json
import unittest
from decimal import Decimal as D
from .common import deps, read, wire

deps()
from . import depth_files as f, depth_dispatch as disp, depth_metrics as met
from ..stage1 import protocol as old
from .review_files import history, claim_proof


class DepthTests(unittest.TestCase):
    def test_all_157_real_payloads_match_paid_medium_except_four_controls(self):
        ms = read(f.path("request-manifest.json"))
        hist, bill, claims = history()
        raw = f.old_responses(bill)
        ids = set()
        caches = set()
        for p in f.roster():
            key = p["blind_id"]
            pkt = read(f.bound_file(f.OLD, "packets/" + key + ".json", p["packet_sha256"]))
            for rep in ("r1", "r2") if p["stability"] else ("r1",):
                cid = f"{key}-Bhigh-{rep}"
                c = claim_proof(key, rep, pkt, p, hist, bill, claims)
                m = ms[cid]
                medium, images, fp = f.medium_row(p, pkt, rep, hist, bill, c, raw[m["medium_id"]])
                real = f.load_wire(m)
                high = json.loads(real)
                self.assertEqual((wire(f.alter(medium)) + "\n").encode(), real)
                self.assertEqual(f.original_fingerprint(high), fp)
                self.assertEqual(
                    fp, read(f.MEDIUM / "receipts" / (m["medium_id"] + ".json"))["sent_sha256"]
                )
                self.assertEqual(m["claim_receipt_sha256"], c["receipt_sha256"])
                schema = high["body"]["text"]["format"]["schema"]["properties"]["result"]["anyOf"][1]
                self.assertEqual(list(schema["properties"]), ["dimensions", "overall", "risks"])
                self.assertEqual(schema["required"], ["dimensions", "overall", "risks"])
                self.assertEqual(images, m["n_images"])
                self.assertEqual(high["custom_id"], cid)
                caches.add(high["body"]["prompt_cache_key"])
                ids.add(cid)
        self.assertEqual(ids, set(ms))
        self.assertEqual(len(caches), 157)

    def test_wrong_prompt_order_and_claim_changes_break_fingerprint(self):
        m = next(iter(read(f.path("request-manifest.json")).values()))
        for part in ("prompt", "order", "claims"):
            h = json.loads(f.load_wire(m))
            b = h["body"]
            if part == "prompt":
                b["input"][0]["content"] += "x"
            if part == "order":
                props = b["text"]["format"]["schema"]["properties"]
                b["text"]["format"]["schema"]["properties"] = dict(reversed(list(props.items())))
            if part == "claims":
                b["input"][1]["content"][1]["text"] += "x"
            self.assertNotEqual(f.original_fingerprint(h), m["medium_sent_sha256"])

    def test_budget_strict_inclusive_boundary_long_and_missing(self):
        self.assertEqual(disp.guard([D(".10")] * 157), D("15.7"))
        for charges in ([D(".1")] * 156, [D(".1")] * 156 + [D("2.4")], [D(".1")] * 156 + [D("2.41")]):
            with self.assertRaises(ValueError):
                disp.guard(charges)
        for z in (0, True, 272001):
            with self.assertRaises(ValueError):
                disp.upper(z)
        self.assertEqual(disp.upper(1), D(".05120125"))

    def test_gate_limits(self):
        rows = [
            dict(state="scored", transport="completed", output_tokens=8500, quotes=20, exact=19)
            for _ in range(5)
        ]
        self.assertTrue(disp.gate(rows)["pass"])
        for k, v in (
            ("output_tokens", 8501),
            ("transport", "incomplete"),
            ("exact", 18),
            ("state", "schema"),
        ):
            self.assertFalse(disp.gate([rows[0] | {k: v}] + rows[1:])["pass"])
        self.assertFalse(
            disp.gate([dict(r, quotes=0, exact=0, state="recognized") for r in rows])["pass"]
        )

    def test_distinct_cohorts_stability_and_canary_partition(self):
        roster = f.roster()
        dry = read(f.path("dry-run.json"))
        ids = [k for entries in dry["groups"].values() for k in entries]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 157)
        self.assertEqual(dry["groups"]["canary"], f.choose(list(reversed(roster))))
        self.assertEqual(len(dry["groups"]["canary"]), 5)
        self.assertTrue(all(x <= 140_000_000 for x in dry["group_bytes"].values()))
        self.assertFalse(
            {p["family"] for p in roster if p["cohort"] == "main"}
            & {p["family"] for p in roster if p["cohort"] == "pdf"}
        )

    def test_two_penalties_and_weights(self):
        r = {
            "dimensions": {k: {"score": i} for i, k in enumerate(old.DIMS, 1)},
            "risks": {"comparators_cost": {}},
            "overall": 8,
        }
        for level, number in (("none", 0), ("minor", 1), ("uncertain", 1), ("major", 2)):
            r["risks"]["comparators_cost"]["level"] = level
            z = met.transparent(r)
            self.assertEqual(z["equal"], 4)
            self.assertAlmostEqual(z["equal_minus_comp"], 4 - 0.3 * number)
            self.assertAlmostEqual(
                z["value_weighted_comp"], (2 + 3 + 1.5 + 4 + 5 + 9 + 7) / 8.5 - 0.3 * number
            )
            self.assertEqual(z["direct"], 8)

    def test_nfkc_whitespace_unique_in_block_with_body_region(self):
        pkt = {
            "blocks": [
                {"id": "B1", "kind": "heading", "text": "2 Methods"},
                {"id": "B2", "kind": "paragraph", "text": "A ﬁxed\n   ﬂow. ofﬁce office."},
            ]
        }
        qs = [
            {
                "field": "f",
                "block_id": "B2",
                "quote": q,
                "block_exact": False,
                "strict": False,
                "location": "unmatched",
            }
            for q in ("A fixed flow.", "office", "other")
        ]
        aud = met.audit(pkt, {"quotes": qs})
        self.assertTrue(aud["quotes"][0]["strict"]["nfkc_whitespace"])
        self.assertFalse(aud["quotes"][0]["exact"]["whitespace"])
        self.assertFalse(aud["quotes"][1]["exact"]["nfkc_whitespace"])
        self.assertFalse(aud["quotes"][2]["exact"]["nfkc_whitespace"])
        self.assertEqual(met.audit_summary([aud])["recovery"]["ligatures_and_whitespace"], 1)
        single = met.audit(pkt, {"quotes": qs[:1]})
        papers = met.audit_summary([single])["paper_attribution"]
        self.assertEqual(papers["rescued_by_nfkc_whitespace"], 1)
        self.assertEqual(papers["ligature_needed_and_sufficient_with_whitespace"], 1)

    def test_held_out_ridge_uses_no_self_target(self):
        from ..stage1 import evaluation as base

        group = [
            {
                "blind_id": str(i),
                "family": str(i),
                "type": "method",
                "edition": "e",
                "tier": "Poster" if i % 2 else "Reject",
                "ratings": [i + 1, i + 2],
            }
            for i in range(12)
        ]
        feat = {p["blind_id"]: [float(i), float("nan")] for i, p in enumerate(group)}
        for alpha in (1, 20):
            pred, _, folds = base.oof(group, feat, {}, alpha)
            for fold in folds.values():
                self.assertTrue(set(fold["train_ids"]).isdisjoint(fold["held_out_ids"]))
            altered = [p | {"ratings": [100]} if p["blind_id"] == "0" else p for p in group]
            self.assertEqual(pred["0"], base.oof(altered, feat, {}, alpha)[0]["0"])
