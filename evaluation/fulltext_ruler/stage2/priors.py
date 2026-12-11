"""Version-pinned public metadata, citation direction and conditional retrieval."""

from pathlib import Path
import re
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from email.utils import parsedate_to_datetime
import fcntl
import xml.etree.ElementTree as ET

from .common import OLD, OUT, digest, digest_bytes, output, papers, read, save, save_bytes
from .index import aid_upper, allowed, dbopen, top
from .abstract_page import records
from .blind import DECISION
from ..retrieval import exclude, instant, normalize
from ..stage1.reference_check import target_hit


def acquire(url, name, *, network, cap=24_000_000):
    p = output(name)
    if p.exists():
        return p
    if not network:
        raise OSError("uncached official version")
    if urlsplit(url).hostname not in ("arxiv.org", "export.arxiv.org") or not url.startswith(
        "https://"
    ):
        raise ValueError("unapproved host")
    clock = output("public/arxiv-courtesy.json")
    with output("public/arxiv-courtesy.lock").open("a+") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if p.exists():
            return p
        for attempt in range(3):
            permitted = read(clock)["next"] if clock.exists() else 0
            while permitted > time.time():
                time.sleep(min(30, permitted - time.time()))
            delay = 3.5
            try:
                req = Request(
                    url,
                    headers={
                        "User-Agent": "FulltextRuler-ResearchSnapshot/2.0 (academic version verification)"
                    },
                )
                with urlopen(req, timeout=40) as f:
                    if urlsplit(f.geturl()).hostname not in ("arxiv.org", "export.arxiv.org"):
                        raise ValueError("unexpected arXiv redirect")
                    raw = f.read(cap + 1)
                break
            except HTTPError as exc:
                if exc.code == 429:
                    retry = exc.headers.get("Retry-After", "")
                    try:
                        delay = max(45.0 * (attempt + 1), float(retry))
                    except ValueError:
                        try:
                            delay = max(
                                45.0 * (attempt + 1),
                                parsedate_to_datetime(retry).timestamp() - time.time(),
                            )
                        except (TypeError, ValueError):
                            delay = 45.0 * (attempt + 1)
                elif exc.code not in (500, 502, 503, 504):
                    raise
                else:
                    delay = 6.0 * (attempt + 1)
                if attempt == 2:
                    raise
            except (OSError, TimeoutError):
                delay = 8.0 * (attempt + 1)
                if attempt == 2:
                    raise
            finally:
                save(clock, {"next": time.time() + delay})
    if not raw or len(raw) > cap:
        raise ValueError("public document size")
    return save_bytes(name, raw)


def official_atoms(wanted, network, sizes=(45, 12)):
    catalog = {}
    err = {}

    def add(f):
        fp = digest(f)
        for r in records(f):
            if r["id"] in wanted:
                root = OLD if f.is_relative_to(OLD) else OUT
                source = ("stage1a/" if root == OLD else "stage2a/") + str(f.relative_to(root))
                catalog.setdefault(r["id"], r | {"raw": source, "raw_sha256": fp})

    for folder in (OLD / "public/v1-atoms", OUT / "public/v1-atoms"):
        for f in sorted(folder.glob("*.xml")):
            add(f)
    for f in sorted((OUT / "public/abs-v1").rglob("*v1.html")):
        add(f)

    def fetch_group(ids):
        qs = urlencode({"id_list": ",".join(x + "v1" for x in ids), "max_results": len(ids)})
        name = "public/v1-atoms/" + digest_bytes(qs.encode())[:24] + ".xml"
        try:
            add(
                acquire(
                    "https://export.arxiv.org/api/query?" + qs, name, network=network, cap=2_000_000
                )
            )
        except (OSError, ValueError, ET.ParseError) as exc:
            err.update({a: str(exc)[:135] for a in ids})

    for group_size in sizes if network else sizes[:1]:
        missing = sorted(wanted - catalog.keys())
        for i in range(0, len(missing), group_size):
            fetch_group(missing[i : i + group_size])
    for k in wanted - catalog.keys():
        err.setdefault(k, "no confirmed v1 in official Atom reply")
    return catalog, {k: v for k, v in err.items() if k not in catalog}


def sourcefile(label, fp):
    prefix, rel = label.split("/", 1)
    if prefix not in ("stage1a", "stage2a") or ".." in Path(rel).parts or not rel.startswith("public/"):
        raise ValueError("invalid public witness path")
    p = (OLD if prefix == "stage1a" else OUT) / rel
    if digest(p) != fp:
        raise ValueError("witness hash changed")
    return p


def refs(aid, need, network):
    # Reuse the same positive complete-bibliography conditions as Stage 1A.
    for root, label in ((OLD, "stage1a"), (OUT, "stage2a")):
        path = root / "public/references" / (aid + "v1.json")
        if path.exists():
            obj = read(path)
            if obj.get("resolved"):
                sourcefile(label + "/" + obj["source"], obj["sha256"])
            return obj | {"scope": label}
    if not need:
        return {}
    try:
        from bs4 import BeautifulSoup

        raw = acquire(
            "https://arxiv.org/html/" + aid + "v1",
            "public/prior-html/" + aid + "v1.html",
            network=network,
        )
        soup = BeautifulSoup(raw.read_bytes(), "html.parser")
        front = " ".join(
            [
                str(soup.find("link", rel="canonical")),
                str(soup.find("meta", attrs={"name": "citation_arxiv_id"})),
            ]
            + [a.get("href", "") for a in soup.find_all("a", href=True)[:90]]
        )
        if aid + "v1" not in front:
            raise ValueError("missing v1 identity marker")
        parsed = []
        for entry in soup.select("li.ltx_bibitem"):
            title = entry.select_one(".ltx_bib_title, .ltx_title, .ltx_bib_article_title")
            ids = re.findall(
                r"(?:arxiv[:./ ]+|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5}|[a-z-]+/\d{7})",
                str(entry),
                re.I,
            )
            parsed.append(
                {
                    "title": title.get_text(" ", strip=True) if title else "",
                    "ids": ["arxiv:" + x for x in sorted(set(ids))],
                    "raw_text": " ".join(entry.stripped_strings),
                }
            )
        obj = {
            "resolved": bool(parsed)
            and all(x["raw_text"] and (x["ids"] or x["title"]) for x in parsed),
            "references": parsed,
            "source": str(raw.relative_to(OUT)),
            "sha256": digest(raw),
        }
    except (OSError, ValueError) as exc:
        obj = {"resolved": False, "references": [], "reason": str(exc)[:140]}
    if network:
        save("public/references/" + aid + "v1.json", obj)
    return obj | {"scope": "stage2a"}


def filter_card(k, rec, cut, fam, witness, score):
    from rapidfuzz.fuzz import ratio, token_sort_ratio

    aid = rec["id"]
    bound = aid_upper(aid)
    if (
        not bound
        or not allowed(rec["categories"])
        or not instant(rec["published"])
        or instant(rec["published"]) >= bound
    ):
        return None, "version_date_or_category_unverified"
    upper = bound.isoformat().replace("+00:00", "Z")
    family = fam["family"]
    txt = rec["title"] + " " + rec["abstract"]
    rr = list(witness.get("references", []))
    if DECISION.search(txt) or re.search(
        r"(?i)\b(?:decision notification|camera.ready version|meta.review|reviewer [1234] (?:said|commented))",
        txt,
    ):
        return None, "posthoc_language"
    if target_hit(txt, family) or any(target_hit(r.get("raw_text", ""), family) for r in rr):
        return None, "target_reference_or_self"
    rr.extend(
        {"ids": ["arxiv:" + m]}
        for m in re.findall(r"(?:arxiv[:./ ]+|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})", txt, re.I)
    )
    canonical = {
        "ids": ["arxiv:" + aid],
        "title": rec["title"],
        "abstract": rec["abstract"],
        "archived_version_verified": True,
        "version_public_upper": upper,
        "outgoing_refs_resolved": witness.get("resolved", False),
        "outgoing_refs": rr,
    }
    reason = exclude(canonical, family, cut, fam["earliest_lower_bound"])
    if reason:
        return None, reason
    t, a = normalize(rec["title"]), normalize(rec["abstract"])
    sim = max(
        max(
            ratio(t, normalize(f["title"])),
            token_sort_ratio(t, normalize(f["title"])),
            ratio(a, normalize(f["abstract"])),
        )
        for f in family
    )
    if sim >= 75:
        return None, "same_work_or_near_duplicate" if sim >= 90 else "ambiguous_work_identity"
    date = bound.replace(day=1)
    from datetime import timedelta

    month = (date - timedelta(days=1)).strftime("%Y-%m")
    return {
        "prior_work_id": "W" + digest_bytes((k + "|" + aid + "v1").encode())[:12],
        "arxiv_id": aid,
        "version": 1,
        "title": rec["title"],
        "abstract": rec["abstract"],
        "public_month": month,
        "public_upper_utc": upper,
        "bm25": score,
        "raw": rec["raw"],
        "raw_sha256": rec["raw_sha256"],
        "citation_proof": "predates_earliest_lower"
        if bound < instant(fam["earliest_lower_bound"])
        else "complete_versioned_references",
        "reference_witness": witness.get("scope", "") + "/" + witness["source"]
        if witness.get("resolved")
        else None,
        "reference_sha256": witness.get("sha256") if witness.get("resolved") else None,
    }, None


def rank(only=None):
    from concurrent.futures import ThreadPoolExecutor
    from .common import DATES, wire

    queries = read(output("queries.json"))
    ranks = {}
    for e in [only] if only else DATES:
        data = read(output("index/coverage-" + e + ".json"))
        p = output("index/" + e + ".sqlite")
        if digest(p) != data["sha256"]:
            raise ValueError("cutoff index changed")
        keys = [paper["blind_id"] for paper in papers() if paper["edition"] == e]

        def ranked(k):
            cache = "index/ranks/" + k + ".json"
            binding = digest_bytes((data["sha256"] + wire(queries[k])).encode())
            dst = output(cache)
            if dst.exists():
                obj = read(dst)
                if obj["binding"] == binding:
                    return k, obj["top30"]
            con = dbopen("file:" + str(p) + "?mode=ro")
            try:
                ret = top(con, queries[k], 30)
            finally:
                con.close()
            save(cache, {"binding": binding, "top30": ret})
            return k, ret

        with ThreadPoolExecutor(3) as pool:
            ranks.update(pool.map(ranked, keys))
    save("bm25-" + only + ".json" if only else "bm25-top30.json", ranks)


def recall_ids(ranks, families):
    def same_id(k, aid):
        return any("arxiv:" + aid in family["ids"] for family in families[k]["family"])

    return {r["arxiv_id"] for k, rows in ranks.items() for r in rows if not same_id(k, r["arxiv_id"])}


def screen(network, only=None, *, cached_metadata=False):
    suffix = "-" + only if only else ""
    ranks = read(output("bm25-" + only + ".json" if only else "bm25-top30.json"))
    families = read(OLD / "private/earliest.json")
    ids = recall_ids(ranks, families)
    cat, errors = official_atoms(ids, network and not cached_metadata)
    if cached_metadata and (OUT / "public/abstract-page-recovery.json").exists():
        recovery = read(OUT / "public/abstract-page-recovery.json")
        errors = {aid: recovery.get(aid, msg) for aid, msg in errors.items()}
    candidates = {}
    audit = {}
    for p in papers():
        k = p["blind_id"]
        if k not in ranks:
            continue
        fam = families[k]
        good = []
        outcomes = []
        for item in ranks[k]:
            aid = item["arxiv_id"]
            card = None
            if any("arxiv:" + aid in f["ids"] for f in fam["family"]):
                reason = "same_work_or_near_duplicate"
            elif aid not in cat:
                reason = "official_v1_unavailable"
            else:
                need = aid_upper(aid) >= instant(fam["earliest_lower_bound"])
                witness = refs(aid, False, False)
                card, reason = filter_card(k, cat[aid], p["deadline"], fam, witness, item["bm25"])
                if need and reason == "unresolved_references":
                    witness = refs(aid, True, network)
                    card, reason = filter_card(k, cat[aid], p["deadline"], fam, witness, item["bm25"])
            if card:
                good.append(card)
            outcomes.append(item | {"reason": reason or "passed"})
        candidates[k] = good[:15]
        audit[k] = {"passed_before_cap": len(good), "retained": len(candidates[k]), "rows": outcomes}
    save(
        "public/v1-status" + suffix + ".json",
        {"wanted": len(ids), "verified": len(cat), "failures": errors},
    )
    save("screening" + suffix + ".json", audit)
    save("candidates" + suffix + ".json", candidates)
