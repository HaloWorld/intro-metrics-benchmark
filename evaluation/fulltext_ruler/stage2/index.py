"""Two independent SQLite FTS5 BM25 corpora. No training or query-time global statistics."""

from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
import re
import sqlite3
import xml.etree.ElementTree as ET

from .common import DATES, OLD, OUT, REG, deps, digest, output, read, save

UTC = timezone.utc
MONTH = {s: i for i, s in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
ARX = re.compile(r"(?:[a-z-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})")
TOKEN = re.compile(r"[a-z][a-z0-9]{1,}", re.I)
STOP = set(
    """the a an on of if to with and or for from between by in which as when how this these
that their two new our using use used at is are be can via based show study approach proposed
propose results performance improves propose model models methods method problem problems data
deep learning neural network networks large scale loss function machine paper tasks task over
than more under have has we existing also system systems experiments techniques into not
where both most its they such across than however algorithm algorithms framework
""".split()
)
fields = ["id", "categories", "versions", "update_date", "title", "abstract"]


@lru_cache(480)
def month_upper(ym):
    y, m = int(ym[:2]), int(ym[2:])
    y += 1900 if y >= 90 else 2000
    return datetime(y + int(m == 12), m % 12 + 1, 2, tzinfo=UTC)


def aid_upper(aid):
    if not ARX.fullmatch(aid):
        return None
    ym = aid.split("/")[-1][:4]
    return month_upper(ym) if 1 <= int(ym[2:]) <= 12 else None


def allowed(cats):
    return any(c.startswith(("cs.", "stat.", "math.", "eess.")) for c in cats.split())


def atom_rows(path):
    ns = "{http://www.w3.org/2005/Atom}"
    for entry in ET.parse(path).getroot().findall(ns + "entry"):
        val = lambda name: " ".join(entry.findtext(ns + name, "").split())
        ident = val("id").split("/abs/")[-1]
        if not ident.endswith("v1") or not ARX.fullmatch(ident[:-2]):
            continue
        if not val("published") or val("published") != val("updated"):
            continue
        cats = " ".join(t.get("term", "") for t in entry.findall(ns + "category"))
        if val("title") and val("summary") and cats:
            yield {
                "id": ident[:-2],
                "title": val("title"),
                "abstract": val("summary"),
                "categories": cats,
                "published": val("published"),
            }


def legacy_atoms():
    result = {}
    for f in sorted((OLD / "public/v1-atoms").glob("*.xml")):
        for doc in atom_rows(f):
            result.setdefault(doc["id"], doc)
    return result


def dbopen(path):
    con = sqlite3.connect(path, uri=isinstance(path, str) and path.startswith("file:"))
    con.execute("PRAGMA cache_size=-48000")
    return con


def schema(con):
    con.execute(
        "CREATE TABLE papers(id TEXT PRIMARY KEY, title TEXT NOT NULL, abstract TEXT NOT NULL, source TEXT NOT NULL)"
    )
    con.execute("""CREATE VIRTUAL TABLE corpus USING fts5(title, abstract, content='papers',
                content_rowid='rowid', tokenize='unicode61 remove_diacritics 2')""")


def insert(con, rows):
    con.executemany("INSERT INTO papers(id,title,abstract,source) VALUES(?,?,?,?)", rows)


def index_text(row, cutoff, versioned):
    """Choose proved as-of text and classification before looking at unversioned text."""
    aid = row["id"]
    upper = aid_upper(aid)
    if upper is None or upper >= cutoff:
        return "v1_public_upper_outside", None
    vs = row["versions"] or []
    if not vs or vs[0].get("version") != "v1":
        return "no_version_history", None
    # Prefer the contemporary v1 Atom, which can restore records revised after cutoff.
    if aid in versioned:
        doc = versioned[aid]
        if datetime.fromisoformat(doc["published"].replace("Z", "+00:00")) < upper:
            return (
                ("official_version1", doc)
                if allowed(doc["categories"])
                else ("outside_categories", None)
            )
    # update_date is a day, not a public timestamp. Guard both the metadata day AND
    # the last revision (release may follow submission). Include an extra UTC day.
    updated = row.get("update_date")
    if updated:
        updated = updated.replace(tzinfo=UTC) + timedelta(days=2)
    if not updated or updated >= cutoff:
        return "asof_unproved_currently_in_scope" if allowed(
            row["categories"] or ""
        ) else "asof_unproved_other_or_unknown_category", None
    try:
        stamp = vs[-1]["created"].split()
        last = datetime(int(stamp[3]), MONTH[stamp[2]], int(stamp[1]), tzinfo=UTC) + timedelta(days=2)
    except (KeyError, ValueError, IndexError, AttributeError):
        return "revision_date_unproved", None
    if last >= cutoff:
        return "revision_date_unproved", None
    if not allowed(row["categories"] or ""):
        return "outside_categories", None
    if not row["title"] or not row["abstract"]:
        return "missing_text", None
    return ("snapshot_v1" if len(vs) == 1 else "snapshot_last_precut_version"), row


def duplicate_choice(rows, cutoff, atoms):
    proven = []
    remaining = []
    for row in rows:
        reason, doc = index_text(row, cutoff, atoms)
        if reason == "official_version1":
            return reason, doc
        if reason in ("snapshot_v1", "snapshot_last_precut_version", "outside_categories"):
            proven.append((row["update_date"] or datetime.min, reason, doc))
        else:
            remaining.append((reason, doc))
    if proven:
        stamp = max(x[0] for x in proven)
        latest = [(reason, doc) for date, reason, doc in proven if date == stamp]
        identity = {
            (why, (r["title"], r["abstract"], r["categories"]) if r else None) for why, r in latest
        }
        return latest[0] if len(identity) == 1 else ("asof_unproved_conflicting_duplicate", None)
    return min(remaining, key=lambda x: (x[0] != "asof_unproved_currently_in_scope", x[0]))


def scan():
    deps()
    import pyarrow.parquet as pq

    cuts = {e: datetime.fromisoformat(s.replace("Z", "+00:00")) for e, s in DATES.items()}
    listing = read(REG / "files.json")
    manifest = read(OLD / "registry-coverage.json")
    if len(listing) != 11 or manifest["records"] != 3224635:
        raise ValueError("unexpected registry")
    seen = set()
    duplicate = {}
    for f in listing:
        for b in pq.ParquetFile(REG / Path(f["path"]).name).iter_batches(
            columns=["id"], batch_size=60000
        ):
            for k in b.column(0).to_pylist():
                if k in seen:
                    duplicate.setdefault(k, [])
                else:
                    seen.add(k)
    unique = len(seen)
    del seen
    files = {}
    cx = {}
    totals = {e: Counter() for e in cuts}
    atoms = legacy_atoms()
    for e in cuts:
        path = output("index/" + e + ".building.sqlite")
        if path.exists():
            path.unlink()
        cx[e] = dbopen(path)
        cx[e].execute("PRAGMA journal_mode=OFF")
        schema(cx[e])
        cx[e].execute("CREATE TABLE pending(id TEXT PRIMARY KEY, reason TEXT NOT NULL)")
    count = 0
    for file in sorted(listing, key=lambda r: r["path"]):
        path = REG / Path(file["path"]).name
        if path.stat().st_size != file["size"] or digest(path) != file["lfs"]["oid"]:
            raise ValueError("unverified parquet shard " + path.name)
        files[path.name] = file["lfs"]["oid"]
        for batch in pq.ParquetFile(path).iter_batches(batch_size=2048, columns=fields):
            rows = batch.to_pylist()
            count += len(rows)
            singles = []
            for row in rows:
                if row["id"] in duplicate:
                    duplicate[row["id"]].append(row)
                else:
                    singles.append(row)
            for e, cut in cuts.items():
                buffered = []
                pending = []
                for row in singles:
                    why, doc = index_text(row, cut, atoms)
                    if why.startswith("asof_unproved") or why == "revision_date_unproved":
                        pending.append((row["id"], why))
                    totals[e][why] += 1
                    if doc is not None:
                        buffered.append((row["id"], doc["title"], doc["abstract"], why))
                insert(cx[e], buffered)
                cx[e].executemany("INSERT INTO pending VALUES(?,?)", pending)
        for con in cx.values():
            con.commit()
        print("indexed", path.name, count, flush=True)
    if count != 3224635:
        raise ValueError("incomplete scan")
    for e, con in cx.items():
        for aid, records in sorted(duplicate.items()):
            why, doc = duplicate_choice(records, cuts[e], atoms)
            totals[e][why] += 1
            if doc is not None:
                insert(con, [(aid, doc["title"], doc["abstract"], why)])
            if why.startswith("asof_unproved") or why == "revision_date_unproved":
                con.execute("INSERT INTO pending VALUES(?,?)", (aid, why))
        if sum(totals[e].values()) != unique:
            raise ValueError("duplicate accounting mismatch")
        con.commit()
        con.close()
    save(
        "index/scan.json",
        {
            "scanned": count,
            "registry_revision": manifest["revision"],
            "shards": files,
            "unique_arxiv_ids": unique,
            "duplicate_ids": len(duplicate),
            "duplicate_rows_excluded_from_idf": count - unique,
            "pinned_legacy_atom_records": len(atoms),
            "editions": {e: dict(totals[e]) for e in cuts},
        },
    )


def register_versions():
    """Index only identifiers and proof of v1 chronology, independent of subject labels."""
    from .common import guarded
    import pyarrow.parquet as pq

    final = output("index/registered-v1.sqlite")
    manifest = output("index/registered-v1.json")
    scan = read(output("index/scan.json"))
    if manifest.exists() and final.exists():
        saved = read(manifest)
        if saved["shards"] == scan["shards"] and saved["sha256"] == digest(final):
            return final
    temp = output("index/registered-v1.building.sqlite")
    if temp.exists():
        temp.unlink()
    db = dbopen(temp)
    db.execute("PRAGMA journal_mode=OFF")
    db.execute("CREATE TABLE v1(id TEXT PRIMARY KEY,public_upper INTEGER NOT NULL) WITHOUT ROWID")
    seen = 0
    for filename, fp in scan["shards"].items():
        f = guarded(REG / filename)
        if digest(f) != fp:
            raise ValueError("registry input changed")
        for b in pq.ParquetFile(f).iter_batches(columns=["id", "versions"], batch_size=8192):
            rows = []
            for row in b.to_pylist():
                seen += 1
                vs = row["versions"] or []
                bound = aid_upper(row["id"])
                if not bound or not vs or vs[0].get("version") != "v1":
                    continue
                try:
                    stamp = vs[0]["created"].split()
                    created = datetime(int(stamp[3]), MONTH[stamp[2]], int(stamp[1]), tzinfo=UTC)
                except (KeyError, ValueError, AttributeError, IndexError):
                    continue
                if created < bound:
                    rows.append((row["id"], int(bound.timestamp())))
            db.executemany("INSERT OR IGNORE INTO v1 VALUES(?,?)", rows)
        db.commit()
    count = db.execute("SELECT count(*) FROM v1").fetchone()[0]
    db.close()
    if seen != scan["scanned"]:
        raise ValueError("incomplete v1 pass")
    temp.replace(final)
    save(
        manifest,
        {
            "rows_checked": seen,
            "unique_with_version_month_proof": count,
            "shards": scan["shards"],
            "sha256": digest(final),
        },
    )
    return final


def insert_proven(db, e, cutoff):
    # The dated source controls subject eligibility, including historic
    # cross-lists that the current classification no longer shows. The
    # contemporary registry's text is never inserted into the final FTS.
    db.execute(
        """INSERT INTO papers(id,title,abstract,source)
        SELECT h.id,CASE WHEN b.source='official_version1' THEN b.title ELSE h.title END,
               CASE WHEN b.source='official_version1' THEN b.abstract ELSE h.abstract END,
               CASE WHEN b.source='official_version1' THEN 'official_version1'
                    WHEN b.id IS NOT NULL THEN 'dated_historical_existing'
                    WHEN p.id IS NOT NULL THEN 'dated_historical_snapshot'
                    ELSE 'dated_historical_category_restored' END
        FROM old.historical h JOIN reg.v1 v ON v.id=h.id
        LEFT JOIN base.papers b ON b.id=h.id LEFT JOIN base.pending p ON p.id=h.id
        WHERE h.edition=? AND v.public_upper<? AND h.title!='' AND h.categories!='[conflicting]'
        ORDER BY h.id""",
        (e, cutoff),
    )
    db.execute(
        """INSERT INTO papers(id,title,abstract,source)
        SELECT b.id,b.title,b.abstract,'official_version1_without_bulk_record'
        FROM base.papers b JOIN reg.v1 v ON v.id=b.id
        LEFT JOIN old.historical h ON h.edition=? AND h.id=b.id
        WHERE b.source='official_version1' AND v.public_upper<? AND h.id IS NULL ORDER BY b.id""",
        (e, cutoff),
    )


def build(only=None):
    from .history import historical_texts

    if not (OUT / "index/scan.json").exists():
        scan()
    registry = register_versions()
    scan_report = read(output("index/scan.json"))
    report = scan_report | {
        "history": {"verified": True, "releases": {}},
        "editions": {},
        "index_rule": "archived-category-intersection-v2",
    }
    for e in [only] if only else DATES:
        hist, manifest = historical_texts(e)
        if not hist or e not in manifest["releases"]:
            raise ValueError("dated archive missing for " + e)
        release = manifest["releases"][e]
        gap_path = output("index/gap-proof-" + e + ".json")
        gap = read(gap_path) if gap_path.exists() else {"requested": 0, "verified": {}}
        if gap.get("archive_sha256", release["zip_sha256"]) != release["zip_sha256"]:
            raise ValueError("historical gap proof changed")
        gap_sha = digest(gap_path) if gap["requested"] else ""
        report["history"]["releases"][e] = release
        info = output("index/coverage-" + e + ".json")
        final = output("index/" + e + ".sqlite")
        if info.exists() and final.exists():
            prev = read(info)
            if (
                prev.get("index_rule") == report["index_rule"]
                and prev["archive_sha256"] == release["zip_sha256"]
                and prev.get("gap_sha256", "") == gap_sha
                and prev["sha256"] == digest(final)
            ):
                report["editions"][e] = prev
                hist.db.close()
                continue
        work = output("index/" + e + ".restoring.sqlite")
        if work.exists():
            work.unlink()
        db = dbopen(work)
        db.execute("PRAGMA journal_mode=OFF")
        schema(db)
        db.execute("ATTACH DATABASE ? AS old", (str(hist.path),))
        db.execute("ATTACH DATABASE ? AS reg", (str(registry),))
        db.execute("ATTACH DATABASE ? AS base", (str(output("index/" + e + ".building.sqlite")),))
        cutoff = int(datetime.fromisoformat(DATES[e].replace("Z", "+00:00")).timestamp())
        insert_proven(db, e, cutoff)
        db.execute("CREATE TEMP TABLE gap_proved(id TEXT PRIMARY KEY,inscope INTEGER NOT NULL)")
        for aid, doc in sorted(gap["verified"].items()):
            if not db.execute(
                """SELECT 1 FROM reg.v1 r LEFT JOIN old.historical h ON h.edition=? AND h.id=r.id
                            WHERE r.id=? AND r.public_upper<? AND h.id IS NULL""",
                (e, aid, cutoff),
            ).fetchone():
                raise ValueError("invalid independent gap witness")
            inscope = allowed(doc["categories"])
            db.execute("INSERT INTO gap_proved VALUES(?,?)", (aid, inscope))
            if inscope:
                db.execute(
                    "INSERT OR IGNORE INTO papers(id,title,abstract,source) VALUES(?,?,?,'official_v1_gap_backfill')",
                    (aid, doc["title"], doc["abstract"]),
                )
        counts = dict(db.execute("SELECT source,count(*) FROM papers GROUP BY source"))
        n = sum(counts.values())
        eligible = db.execute("SELECT count(*) FROM reg.v1 WHERE public_upper<?", (cutoff,)).fetchone()[
            0
        ]
        counts["v1_public_upper_or_version_unproven"] = scan_report["unique_arxiv_ids"] - eligible
        outside, conflict = db.execute(
            """SELECT sum(h.title='' AND h.categories!='[conflicting]'),sum(h.categories='[conflicting]')
            FROM old.historical h JOIN reg.v1 v ON v.id=h.id WHERE h.edition=? AND v.public_upper<?""",
            (e, cutoff),
        ).fetchone()
        counts["dated_historical_outside_categories"] = outside
        counts["conflicting_archived_records_quarantined"] = conflict
        negative = db.execute("SELECT count(*) FROM gap_proved WHERE inscope=0").fetchone()[0]
        counts["official_gap_outside_categories"] = negative
        marked = db.execute(
            """SELECT count(*) FROM reg.v1 v LEFT JOIN old.historical h ON h.id=v.id AND h.edition=?
            LEFT JOIN base.papers b ON b.id=v.id LEFT JOIN base.pending p ON p.id=v.id
            WHERE v.public_upper<? AND h.id IS NULL AND NOT EXISTS(SELECT 1 FROM gap_proved g WHERE g.id=v.id)
            AND (b.source IN ('snapshot_v1','snapshot_last_precut_version')
            OR p.reason='asof_unproved_currently_in_scope')""",
            (e, cutoff),
        ).fetchone()[0]
        counts["asof_unproved_currently_in_scope"] = marked
        counts["asof_unproved_other_or_unknown_category"] = (
            eligible - n - outside - conflict - negative - marked
        )
        if min(counts.values()) < 0 or sum(counts.values()) != scan_report["unique_arxiv_ids"]:
            raise ValueError("index accounting mismatch")
        db.execute("INSERT INTO corpus(corpus) VALUES('rebuild')")
        db.execute("INSERT INTO corpus(corpus) VALUES('integrity-check')")
        db.commit()
        db.close()
        hist.db.close()
        work.replace(final)
        entry = {
            "index_rule": report["index_rule"],
            "cutoff": DATES[e],
            "documents": n,
            "accounting": counts,
            "archive_sha256": release["zip_sha256"],
            "registered_time_eligible": eligible,
            "gap_sha256": gap_sha,
            "gap_ids_requested": gap["requested"],
            "gap_ids_verified": len(gap["verified"]),
            "sha256": digest(final),
        }
        save(info, entry)
        report["editions"][e] = entry
    if not only:
        save("index/coverage.json", report)


def expression(query):
    # BM25 uses the edition-wide n(q), average length and document count.
    # Add exact phrase matches alongside individual content terms; a baseline
    # acronym remains a valid single-token query. Sort to make ties replayable.
    atoms, phrases = set(), set()
    for p in query["specific_queries"] + query["cited_baselines"]:
        words = TOKEN.findall(p.lower())
        keywords = [w for w in words if w not in STOP]
        atoms.update(keywords[:12])
        if 2 <= len(words) <= 8 and keywords:
            phrases.add(" ".join(words))
    atoms.update(w for w in TOKEN.findall(query["problem_summary"].lower()) if w not in STOP)
    return " OR ".join('"' + w + '"' for w in sorted(atoms | phrases))


def top(con, query, n=30):
    expr = expression(query)
    if not expr:
        return []
    limit = n + 1
    while True:
        hits = con.execute(
            """SELECT rowid,rank FROM corpus WHERE corpus MATCH ?
                        AND rank MATCH 'bm25(2.5,1.0)' ORDER BY rank LIMIT ?""",
            (expr, limit),
        ).fetchall()
        if len(hits) < limit or hits[n - 1][1] != hits[-1][1]:
            break
        limit *= 2  # include every document tied at the selection boundary
    result = []
    for rowid, weight in hits:
        ident, source = con.execute("SELECT id,source FROM papers WHERE rowid=?", (rowid,)).fetchone()
        result.append({"arxiv_id": ident, "bm25": -weight, "index_text_source": source})
    return sorted(result, key=lambda r: (-r["bm25"], r["arxiv_id"]))[:n]
