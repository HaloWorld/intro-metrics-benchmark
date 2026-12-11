import json
import unittest
from decimal import Decimal
from .common import deps, wire, read

deps()
from . import review_protocol as pr
from . import review_files as files
from . import review_dispatch as dispatch
from . import review_metrics as metrics
from ..stage1 import protocol as old


def answer(arm, k=0):
    ev = {"block_id": "B3", "quote": "Support in appendix."}
    rs = {"risks": {x: {"evidence": ev, "finding": "Checked.", "level": "minor"} for x in old.AXES}}
    if arm == "D2":
        rs["prior_comparisons"] = (
            [{"prior_work_id": "W1", "evidence": ev, "comparison": "A fair comparison."}] if k else []
        )
    rs["dimensions"] = {
        x: {"evidence": ev, "reason": "Evidence present.", "score": 6} for x in old.DIMS
    }
    rs["overall"] = 6
    return {"status": "scored", "result": rs}


PACKET = {
    "blocks": [
        {"id": "B0", "kind": "heading", "text": "2 Method"},
        {"id": "B1", "kind": "paragraph", "text": "Support in appendix."},
        {"id": "B2", "kind": "heading", "text": "References"},
        {"id": "B3", "kind": "paragraph", "text": "Appendix\nSupport in appendix."},
    ]
}


class ReviewContractTests(unittest.TestCase):
    def test_schema_and_scientific_field_order_in_wire(self):
        for a in pr.ARMS:
            r = pr.row("fixture", a, "r1", [], ["01", "00", "00"], [], [])
            raw = (wire(r) + "\n").encode()
            s = pr.schema(a, 0)
            self.assertIn(wire(s).encode(), raw)
            root = json.loads(raw)["body"]["text"]["format"]["schema"]

            def order(x, fields):
                self.assertEqual(list(x["properties"]), fields)
                self.assertEqual(x["required"], fields)

            order(root, ["status", "result"])
            obj = root["properties"]["result"]["anyOf"][1]
            f = ["risks"] + (["prior_comparisons"] if a == "D2" else []) + ["dimensions", "overall"]
            order(obj, f)
            props = obj["properties"]
            order(props["risks"], list(old.AXES))
            order(props["dimensions"], list(old.DIMS))
            order(props["risks"]["properties"]["rigor"], ["evidence", "finding", "level"])
            order(props["dimensions"]["properties"]["originality"], ["evidence", "reason", "score"])
            if a == "D2":
                order(props["prior_comparisons"]["items"], ["prior_work_id", "evidence", "comparison"])
            good = answer(a)
            self.assertTrue(pr.ordered_answer(good, s))
            wrong = {"result": good["result"], "status": "scored"}
            self.assertFalse(pr.ordered_answer(wrong, s))
            self.assertNotEqual(
                raw, (json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n").encode()
            )
        with self.assertRaises(ValueError):
            pr.parse_output('{"status":"recognized","status":"scored"}')

    def test_zero_cards_positive_card_bound_foreign_id_and_duplicate(self):
        for k in (0, 1, 2, 4):
            a = answer("D2", k)
            cards = [{"prior_work_id": "W" + str(i + 1)} for i in range(k)]
            self.assertEqual(pr.assess("D2", a, PACKET, cards)[:2], ("scored", True))
            if k:
                a["result"]["prior_comparisons"][0]["prior_work_id"] = "FOREIGN"
                self.assertEqual(pr.assess("D2", a, PACKET, cards)[0], "foreign_prior_work_id")
            a["result"]["prior_comparisons"] = []
            self.assertEqual(pr.assess("D2", a, PACKET, cards)[0], "schema" if k else "scored")
        self.assertEqual(
            pr.assess("D2", {"status": "no_prior", "result": None}, PACKET, [])[0], "schema"
        )
        a = answer("D2", 1)
        a["result"]["prior_comparisons"] *= 2
        self.assertEqual(
            pr.assess("D2", a, PACKET, [{"prior_work_id": "W1"}, {"prior_work_id": "W2"}])[0],
            "duplicate_prior_work_id",
        )

    def test_body_and_unique_within_block_match_stage1b(self):
        a = answer("B2")
        state, order, d = pr.assess("B2", a, PACKET, [])
        self.assertTrue(d["strict"])
        self.assertFalse(d["quotes"][0]["global_unique"])
        self.assertEqual(d["quotes"][0]["location"], "appendix")
        self.assertIn("B3", old.body_ids(PACKET["blocks"]))
        a["result"]["dimensions"]["clarity"]["evidence"] = {"block_id": "B3", "quote": "absent"}
        self.assertEqual(pr.assess("B2", a, PACKET, [])[0], "scored")
        self.assertFalse(pr.assess("B2", a, PACKET, [])[2]["strict"])
        self.assertFalse(old.quote_valid({"B3": "aaaa"}, {"block_id": "B3", "quote": "aa"}))

    def test_canary_denominators_and_equality(self):
        a = []
        for arm in pr.ARMS:
            for i in range(5):
                a.append(
                    {
                        "id": arm + str(i),
                        "arm": arm,
                        "state": "scored",
                        "transport": "completed",
                        "order_ok": True,
                        "result": answer(arm)["result"],
                        "diag": {"quotes": [{"block_exact": j != 0} for j in range(20)]},
                        "n_cards": 0 if not i else 1,
                    }
                )
        self.assertTrue(dispatch.canary_gate(a)["pass"])
        for sample in a[:4]:
            sample["result"]["risks"]["rigor"]["level"] = "major"
        self.assertFalse(dispatch.canary_gate(a)["pass"])
        a[3]["result"]["risks"]["rigor"]["level"] = "minor"
        self.assertTrue(dispatch.canary_gate(a)["pass"])
        a[-1]["transport"] = "incomplete"
        self.assertFalse(dispatch.canary_gate(a)["pass"])

    def test_budget_cap_strict_and_no_long_context(self):
        self.assertEqual(dispatch.guard([Decimal(".1")] * 314), Decimal("31.4"))
        for data in ([Decimal(".1")] * 313, [Decimal(".1")] * 313 + [Decimal(".7")]):
            with self.assertRaises(ValueError):
                dispatch.guard(data)
        with self.assertRaises(ValueError):
            dispatch.upper(272001, 5632)

    def test_dual_weight_and_transfer_has_no_target_training(self):
        obj = answer("B2")["result"]
        for d in metrics.VALUES:
            obj["dimensions"][d]["score"] = 10
        for d in metrics.SUPPORT:
            obj["dimensions"][d]["score"] = 5
        self.assertEqual(metrics.dual(obj), 8)
        rr = {str(i): answer("B2")["result"] for i in range(9)}
        g = [
            {
                "blind_id": str(i),
                "family": str(i),
                "edition": "e",
                "ratings": [i + 1, i + 2],
                "tier": "Poster" if i % 2 else "Reject",
            }
            for i in range(9)
        ]
        for i, r in rr.items():
            r["dimensions"]["originality"]["score"] = int(i) + 1
        a = metrics.transfer(g[:6], g[6:], rr, 1)
        b = metrics.transfer(g[:6], [p | {"ratings": [100, 101]} for p in g[6:]], rr, 1)
        self.assertEqual(a["predictions"], b["predictions"])
        self.assertTrue(set(a["training_ids"]).isdisjoint(a["predictions"]))


class FrozenReviewPlanTests(unittest.TestCase):
    def test_approved_extra_pair_is_next_zero_main_with_no_new_spend(self):
        papers, cards = files.roster()
        dry = read(files.output("dry-run.json"))
        g = dispatch.augmented_groups(dry, papers, cards)
        zeros = sorted(
            (p for p in papers if p["cohort"] == "main" and not cards[p["blind_id"]]),
            key=files.canary_order,
        )
        self.assertIn(zeros[0]["blind_id"] + "-D2-r1", g["canary"])
        self.assertEqual(g["canary-extra"], [zeros[1]["blind_id"] + "-" + a + "-r1" for a in pr.ARMS])
        self.assertEqual(sum(map(len, g.values())), 314)
        self.assertEqual(sum(len(v) for n, v in g.items() if n.startswith("main-")), 302)
        self.assertEqual(
            set(i for v in g.values() for i in v), set(read(files.output("request-manifest.json")))
        )

    def test_actual_frozen_requests_and_claim_receipt_hashes(self):
        data, cards = files.roster()
        manifest = read(files.output("request-manifest.json"))
        proofs = read(files.output("claims-bindings.json"))
        self.assertEqual((len(manifest), len(proofs)), (314, 157))
        hist, bill, raw = files.history()
        caches = set()
        for p in data:
            k = p["blind_id"]
            pkt = read(files.bound_file(files.OLD, "packets/" + k + ".json", p["packet_sha256"]))
            for rep in ("r1", "r2") if p["stability"] else ("r1",):
                proof = files.claim_proof(k, rep, pkt, p, hist, bill, raw)
                self.assertEqual(proof, proofs[proof["id"]])
                parts = None
                for arm in pr.ARMS:
                    cid = k + "-" + arm + "-" + rep
                    m = manifest[cid]
                    orig = files.load_wire(m)
                    req = json.loads(orig)
                    b = req["body"]
                    q = b["input"][1]["content"]
                    self.assertEqual(m["claims"], proof["id"])
                    self.assertEqual(m["receipt_sha256"], proof["receipt_sha256"])
                    self.assertEqual(
                        q[1]["text"], "Selected introduction claim slots " + wire(proof["slots"])
                    )
                    self.assertEqual(req["custom_id"], cid)
                    self.assertNotIn(b["prompt_cache_key"], caches)
                    caches.add(b["prompt_cache_key"])
                    self.assertEqual(
                        (b["model"], b["reasoning"]["effort"], b["max_output_tokens"]),
                        (old.MODEL, "medium", pr.CAPS[arm]),
                    )
                    self.assertIn(wire(pr.schema(arm, len(cards[k]))).encode(), orig)
                    self.assertEqual(
                        sum(x["type"] == "input_image" for x in q),
                        sum(len(x["figures"]) for x in pkt["blocks"]),
                    )
                    if arm == "B2":
                        parts = q
                    else:
                        self.assertEqual(parts, q[:-1])
                        self.assertEqual(
                            json.loads(q[-1]["text"].split("\n", 1)[1]), pr.public_cards(cards[k])
                        )
                        self.assertTrue(
                            all(set(c) == set(pr.FIELDS) for c in pr.public_cards(cards[k]))
                        )
        dry = read(files.output("dry-run.json"))
        self.assertEqual(len(dry["groups"]["canary"]), 10)
        self.assertTrue(any(not cards[c.split("-")[0]] for c in dry["groups"]["canary"]))
        self.assertTrue(all(v <= files.MAX_BYTES for v in dry["group_bytes"].values()))
