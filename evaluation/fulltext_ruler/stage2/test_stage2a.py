from datetime import datetime, timezone
import sqlite3
import unittest
from decimal import Decimal
from unittest.mock import patch
from jsonschema import ValidationError

from . import batch, index
from .common import deps, papers

deps()
from .blind import clean_text, risk
from .protocol import parse_query, public_view, request, validate_selection
from .priors import filter_card


class TemporalTests(unittest.TestCase):
    def test_unstamped_pdf_requires_unique_version_link_title_and_abstract(self):
        import tempfile
        from pathlib import Path
        from . import audit

        aid = "2001.10000"
        title = "Historical analysis of sparsity in precision matrix estimation"
        abstract = (
            "We estimate sparse precision matrices with a covariance screening step and "
            "evaluate the resulting estimator under a sequence of restricted eigenvalue "
            "conditions and independent measurement noise in a high dimensional setting."
        )
        front = title + " " + abstract
        single = '<div class="submission-history"><strong>[v1]</strong></div>'
        link = '<a href="/pdf/2001.10000v1">View PDF</a>'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.html"
            with (
                patch.object(audit, "OUT", Path(tmp)),
                patch.object(audit, "acquire", return_value=path),
                patch.object(
                    audit, "records", return_value=[{"id": aid, "title": title, "abstract": abstract}]
                ),
            ):
                path.write_text(single + link)
                self.assertEqual(audit.sole_version_proof(aid, front, False)["fraction"], 1.0)
                for markup, pdf in (
                    (single + link.replace(aid + "v1", aid), front),
                    (single.replace("</div>", "<strong>[v2]</strong></div>") + link, front),
                    (single + link, "A different document about matrices"),
                ):
                    path.write_text(markup)
                    with self.assertRaises(ValueError):
                        audit.sole_version_proof(aid, pdf, False)

    def test_official_abstract_page_rejects_latest_version_redirect(self):
        import tempfile
        from pathlib import Path
        from . import abstract_page

        markup = """<meta name="citation_arxiv_id" content="2001.10000"><h1 class="title"><span class="descriptor">Title:</span> Original title</h1>
          <blockquote class="abstract"><span class="descriptor">Abstract:</span> Original version evidence.</blockquote>
          <div class="tablecell subjects">Machine Learning (cs.LG)</div><div class="dateline">Submitted (this version), latest v2</div>
          <div class="submission-history"><strong>[v1]</strong> Fri, 03 Jan 2020 12:00:00 UTC (20KB)
          <strong><a href="/abs/2001.10000v2">[v2]</a></strong></div>"""
        with tempfile.TemporaryDirectory() as tmp, patch.object(abstract_page, "OUT", Path(tmp)):
            f = Path(tmp) / "public/abs-v1/2001.10000v1.html"
            f.parent.mkdir(parents=True)
            f.write_text(markup)
            self.assertEqual(list(abstract_page.records(f))[0]["title"], "Original title")
            f.write_text(
                markup.replace(
                    "<strong>[v1]</strong>", '<strong><a href="/abs/2001.10000v1">[v1]</a></strong>'
                ).replace(
                    '<strong><a href="/abs/2001.10000v2">[v2]</a></strong>', "<strong>[v2]</strong>"
                )
            )
            self.assertEqual(list(abstract_page.records(f)), [])

    def test_archived_subject_and_text_decide_actual_index_membership(self):
        db = sqlite3.connect(":memory:")
        index.schema(db)
        for name in ("old", "reg", "base"):
            db.execute("ATTACH ':memory:' AS " + name)
        db.execute("CREATE TABLE reg.v1(id TEXT,public_upper INTEGER)")
        db.execute(
            "CREATE TABLE old.historical(edition TEXT,id TEXT,title TEXT,abstract TEXT,categories TEXT)"
        )
        db.execute("CREATE TABLE base.papers(id TEXT,title TEXT,abstract TEXT,source TEXT)")
        db.execute("CREATE TABLE base.pending(id TEXT,reason TEXT)")
        db.executemany(
            "INSERT INTO reg.v1 VALUES(?,?)",
            [
                (i, 20 if i == "future" else 1)
                for i in ("stable", "removed", "regained", "future", "official", "unproved")
            ],
        )
        db.executemany(
            "INSERT INTO old.historical VALUES('A',?,?,?,?)",
            [
                ("stable", "Historical title", "past terms", "cs.LG"),
                ("removed", "", "", "physics.gen-ph"),
                ("regained", "Historic cross-list", "past terms", "math.OC"),
                ("future", "Outside time", "future terms", "cs.LG"),
            ],
        )
        db.executemany(
            "INSERT INTO base.papers VALUES(?,?,?,?)",
            [
                (i, "Today's metadata", "future terminology", "snapshot_v1")
                for i in ("stable", "removed", "unproved")
            ]
            + [("official", "Pinned v1", "verified terms", "official_version1")],
        )
        index.insert_proven(db, "A", 20)
        self.assertEqual(
            dict(db.execute("SELECT id,title FROM papers")),
            {"stable": "Historical title", "regained": "Historic cross-list", "official": "Pinned v1"},
        )
        self.assertEqual(
            db.execute("SELECT source FROM papers WHERE id='regained'").fetchone()[0],
            "dated_historical_category_restored",
        )

    def test_true_bm25_against_closed_form(self):
        import math

        db = sqlite3.connect(":memory:")
        index.schema(db)
        rows = [("2001.01000", "kalman posterior", "measurement error", "fixture")]
        rows.extend(
            (f"2001.{1000 + i:05d}", "repeated common", "measurement error", "fixture")
            for i in range(1, 10)
        )
        index.insert(db, rows)
        db.execute("INSERT INTO corpus(corpus) VALUES('rebuild')")
        q = {"specific_queries": ["kalman"], "cited_baselines": [], "problem_summary": ""}
        got = index.top(db, q)
        want = math.log(9.5 / 1.5) * (2.5 * 2.2) / (2.5 + 1.2)
        self.assertEqual([r["arxiv_id"] for r in got], ["2001.01000"])
        self.assertAlmostEqual(got[0]["bm25"], want, places=10)

    cut = datetime(2022, 9, 29, 11, 59, tzinfo=timezone.utc)

    def row(self, aid, title, updated):
        return dict(
            id=aid,
            title=title,
            abstract="latent posterior contraction",
            categories="stat.ML",
            versions=[{"version": "v1", "created": "Thu, 02 Jan 2020 12:13:14 GMT"}],
            update_date=datetime.fromisoformat(updated),
        )

    def test_late_revision_excluded_from_idf_and_replay(self):
        rows = [
            self.row("2001.10000", "Sparse contraction", "2020-01-05"),
            self.row("2001.10001", "Posterior tail", "2020-01-05"),
            self.row("1910.10003", "Posterior moments", "2019-11-03"),
        ]
        future = self.row(
            "2001.10002", "Sparse contraction repeated changed after cutoff", "2024-01-01"
        )

        def run(source):
            c = sqlite3.connect(":memory:")
            index.schema(c)
            for r in source:
                why, d = index.index_text(r, self.cut, {})
                if d:
                    index.insert(c, [(r["id"], d["title"], d["abstract"], why)])
            c.execute("INSERT INTO corpus(corpus) VALUES('rebuild')")
            c.execute("CREATE VIRTUAL TABLE vocab USING fts5vocab(corpus,'row')")
            df = c.execute("SELECT doc,cnt FROM vocab WHERE term='contraction'").fetchone()
            q = {
                "specific_queries": ["sparse contraction"],
                "cited_baselines": [],
                "problem_summary": "posterior",
            }
            return df, index.top(c, q)

        self.assertEqual(run(rows), run(rows + [future]))
        self.assertEqual(run(rows), run(list(reversed(rows))))
        self.assertEqual(run(rows)[0], (3, 4))

    def test_pinned_version_restores_without_late_words(self):
        r = self.row("2001.10002", "future terminology", "2024-01-01")
        v = {
            r["id"]: {
                "title": "historical phrase",
                "published": "2020-01-02T10:00:00Z",
                "categories": "cs.LG",
            }
        }
        why, doc = index.index_text(r, self.cut, v)
        self.assertEqual((why, doc["title"]), ("official_version1", "historical phrase"))
        self.assertIn("unproved", index.index_text(r, self.cut, {})[0])

    def test_month_envelope_categories(self):
        self.assertLess(index.aid_upper("math/0102001"), self.cut)
        r = self.row("2209.12345", "cutoff month", "2022-09-01")
        self.assertIsNone(index.index_text(r, self.cut, {})[1])
        self.assertFalse(index.allowed("physics.data-an"))
        self.assertTrue(index.allowed("physics.data-an stat.ML"))

    def test_duplicate_uses_latest_proved_edition_record_once(self):
        a = self.row("2001.10000", "Precut text", "2020-06-02")
        b = self.row("2001.10000", "Later text cannot enter", "2024-05-04")
        for rows in ([a, b], [b, a], [a, a, b]):
            why, r = index.duplicate_choice(rows, self.cut, {})
            self.assertEqual((why, r["title"]), ("snapshot_v1", "Precut text"))


class BlindTests(unittest.TestCase):
    ident = {
        "titles": {"Contracting Sparse Precision Matrices in High Dimensions"},
        "identifiers": {"FORUMxyz"},
        "names": {"smythe", "zhang"},
    }
    material = {
        "introduction": "We derive posterior contraction rates for covariance estimation under sparse priors. The graphical lasso bounds covariance error."
    }

    def test_identity_and_generic(self):
        for bad in (
            "Smythe covariance",
            "Contracting sparse precision matrices in very high dimensions",
            "FORUMxyz",
            "https://example.org",
            "deep learning for radar",
        ):
            self.assertTrue(risk(bad, self.ident, True), bad)
        self.assertFalse(risk("graphical lasso convergence", self.ident, True))
        cleaned = clean_text(
            "Zhang et al. (2012) investigated graphical lasso. https://example.org We derive a covariance bound.",
            self.ident,
        )
        self.assertNotIn("Zhang", cleaned)
        self.assertNotIn("example.org", cleaned)

    def test_fallback_on_recognition_and_fabricated_baseline(self):
        a = {
            "status": "ready",
            "problem_summary": "We study posterior contraction for covariance estimation.",
            "specific_queries": [
                "sparse covariance priors",
                "graphical lasso bounds",
                "matrix contraction rates",
            ],
            "cited_baselines": ["imaginary baseline"],
        }
        for status, reason in (
            ("ready", "unbound_named_baseline"),
            ("recognized", "recognized"),
            ("unreadable", "unreadable"),
        ):
            q, why = parse_query(a | {"status": status}, self.material, self.ident)
            self.assertEqual(why, reason)
            self.assertTrue(q["specific_queries"])
            self.assertNotIn("imaginary baseline", q["cited_baselines"])

    def test_only_anonymous_sections_before_bibliography_reach_query(self):
        import json
        from . import blind

        packet = {
            "title": "Unsent title",
            "authors": ["Unsent name"],
            "decision": "Accept",
            "intro": [{"text": "We estimate covariance under sparse priors."}],
            "blocks": [
                {"kind": "heading", "text": "2 Related Work"},
                {"kind": "paragraph", "text": "Earlier estimates use graphical lasso."},
                {"kind": "heading", "text": "References"},
                {"kind": "paragraph", "text": "Unsent reference title."},
            ],
        }
        with (
            patch.object(blind, "digest", return_value="fixed"),
            patch.object(blind, "read", return_value=packet),
        ):
            material = blind.anonymous_packet({"blind_id": "x", "packet_sha256": "fixed"}, self.ident)
        payload = request("x", "query", material)["body"]["input"][1]["content"]
        self.assertEqual(
            json.loads(payload),
            {"introduction": packet["intro"][0]["text"], "related_work": packet["blocks"][1]["text"]},
        )
        self.assertNotIn("Unsent", payload)
        with self.assertRaises(ValueError):
            request("x", "query", material | {"decision": "Accept"})

    def test_identifying_relation_quarantines_the_complete_response(self):
        menu = [{"prior_work_id": "W1"}, {"prior_work_id": "W2"}]
        good = {
            "prior_work_id": "W1",
            "relation_type": "direct_competitor",
            "relation_summary": "This estimator regularizes off-diagonal covariance entries.",
        }
        bad = good | {
            "prior_work_id": "W2",
            "relation_summary": "It supplies a baseline for Contracting Sparse Precision Matrices in High Dimensions.",
        }
        with self.assertRaises(ValueError):
            validate_selection({"selected": [good, bad]}, menu, self.ident)

    def test_zero_cards_scope_and_duplicates(self):
        c = [
            {
                "prior_work_id": "W1",
                "title": "B",
                "public_month": "2015-02",
                "abstract": "https://example.org baseline.",
            }
        ]
        ok = {
            "prior_work_id": "W1",
            "relation_type": "direct_competitor",
            "relation_summary": "It derives covariance bounds using a different penalty.",
        }
        self.assertEqual([], validate_selection({"selected": []}, c, self.ident))
        self.assertEqual(len(validate_selection({"selected": [ok]}, c, self.ident)), 1)
        for entries in ([ok, ok], [ok | {"prior_work_id": "W2"}]):
            with self.assertRaises(ValueError):
                validate_selection({"selected": entries}, c, self.ident)
        with self.assertRaises(ValidationError):
            validate_selection({"selected": [ok | {"relation_type": "general"}]}, c, self.ident)
        self.assertNotIn("example.org", public_view(c[0])["abstract"])
        with self.assertRaises(ValueError):
            request("k", "select", {"problem_summary": "x", "candidates": [c[0] | {"citations": 130}]})

    def test_window_ref_proof_and_renamed_self(self):
        fam = {
            "family": [
                {
                    "ids": ["forum:example"],
                    "title": "Learning Equilibrium Times With Spatial Fracture Processes",
                    "abstract": "A spatial diffusion law for dynamic surface geometry.",
                }
            ],
            "earliest_lower_bound": "2019-06-01T00:00:00Z",
        }
        rec = {
            "id": "2002.01000",
            "categories": "math.OC",
            "published": "2020-02-02T10:00:00Z",
            "title": "Stochastic convex descent",
            "abstract": "We bound variance for a convex minimization problem.",
            "raw": "stage2a/public/fixture",
            "raw_sha256": "x",
        }
        args = ("k", rec, "2022-09-29T11:59:00Z", fam)
        self.assertEqual(filter_card(*args, {}, 2)[1], "unresolved_references")
        w = {
            "resolved": True,
            "references": [{"title": "Convex sets and separation", "ids": []}],
            "source": "public/fixture",
            "sha256": "x",
            "scope": "stage2a",
        }
        self.assertIsNone(filter_card(*args, w, 2)[1])
        w["references"] = [{"title": fam["family"][0]["title"], "ids": []}]
        self.assertIsNotNone(filter_card(*args, w, 2)[1])
        fam["earliest_lower_bound"] = "2022-06-01T00:00:00Z"
        self.assertIsNone(filter_card(*args, {}, 2)[1])
        self.assertIsNotNone(
            filter_card("k", rec | {"abstract": fam["family"][0]["abstract"]}, args[2], fam, {}, 2)[1]
        )


class BudgetTests(unittest.TestCase):
    def test_two_step_reserved_budget_and_equality(self):
        self.assertLess(batch.guard([2500] * 117), Decimal(4))
        self.assertLess(batch.guard([2500] * 117, [5500] * 117), batch.guard([2500] * 117))
        for q, s in [
            ([15000] * 117, None),
            ([2000] * 116, None),
            ([2000] * 117, [10001] * 117),
            ([2000] * 117, [0] * 117),
        ]:
            with self.assertRaises(ValueError):
                batch.guard(q, s)
        with patch.object(batch, "LIMIT", batch.guard([2500] * 117)):
            with self.assertRaises(ValueError):
                batch.guard([2500] * 117)

    def test_billed_cost_never_above_matching_ceiling(self):
        u = {
            "input_tokens": 2200,
            "output_tokens": 1536,
            "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 2200},
        }
        self.assertEqual(batch.actual(u), batch.upper(2200, 1536))
        u["input_tokens_details"] = {"cached_tokens": 100, "cache_write_tokens": 50}
        self.assertLess(batch.actual(u), batch.upper(2200, 1536))

    def test_locked_scope(self):
        data = papers()
        self.assertEqual(sum(p["cohort"] == "main" for p in data), 100)
        self.assertEqual(len({p["blind_id"] for p in data}), 117)

    def test_audit_is_fixed_before_card_selection(self):
        from .audit import draw

        roster = [{"blind_id": str(i), "cohort": "main" if i < 37 else "pdf"} for i in range(50)]
        families = {
            str(i): {"preprint_status": ("verified_prior" if i % 6 == 0 else "none_located")}
            for i in range(50)
        }
        sample = draw(roster, families)
        self.assertEqual(len(set(sample)), 24)
        self.assertEqual(sample, draw(list(reversed(roster)), families))
        self.assertEqual(
            {
                (p["cohort"], families[p["blind_id"]]["preprint_status"])
                for p in roster
                if p["blind_id"] in sample
            },
            {(g, f) for g in ("main", "pdf") for f in ("none_located", "verified_prior")},
        )
