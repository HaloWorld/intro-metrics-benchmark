"""Retrieve blind topic queries and freeze only specific, pre-cutoff public versions."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import gzip
import heapq
import json
from math import log
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

from .common import OUT, anonymous_inputs, order, read, sha, wire, write
from .registry import DIR, REV, metadata
from .public_data import fetch
from ..data import digest
from ..retrieval import exclude, instant, normalize, similarity

TOPICS = """reinforcement learning|policy gradient|offline reinforcement learning|model based reinforcement learning|imitation learning|multi agent|markov decision|policy optimization|value function|optimal transport|stochastic gradient|gradient descent|convex optimization|nonconvex optimization|optimization algorithm|convergence rate|sample complexity|generalization error|generalization bound|minimax|online learning|regret bound|bandit|kernel method|neural tangent kernel|ridge regression|linear regression|logistic regression|causal inference|causal discovery|conditional independence|mutual information|bayesian inference|variational inference|monte carlo|markov chain|stochastic process|probabilistic model|posterior distribution|uncertainty estimation|distribution shift|domain adaptation|out of distribution|domain generalization|distributionally robust|adversarial training|adversarial robustness|certified robustness|differential privacy|privacy preserving|federated learning|fairness|class imbalance|label noise|noisy labels|contrastive learning|representation learning|self supervised|semi supervised|unsupervised learning|supervised learning|transfer learning|continual learning|multitask learning|multi task learning|meta learning|few shot|zero shot|active learning|graph neural network|graph representation|graph classification|node classification|graph generation|graph learning|message passing|knowledge graph|generative model|diffusion model|score matching|normalizing flow|variational autoencoder|generative adversarial|image synthesis|image generation|image classification|object detection|semantic segmentation|image segmentation|vision transformer|convolutional neural|visual representation|point cloud|image reconstruction|inverse problem|object recognition|video prediction|language model|natural language|machine translation|text generation|sequence modeling|transformer model|attention mechanism|self attention|information retrieval|question answering|speech recognition|knowledge distillation|model compression|network pruning|neural architecture search|network architecture|loss function|weight decay|learning rate|batch normalization|neural network|deep learning|training dynamics|feature selection|feature learning|feature extraction|super resolution|time series|anomaly detection|matrix factorization|matrix completion|low rank|spectral method|singular value|clustering|nearest neighbor|density estimation|classification accuracy|data augmentation|data efficiency|dataset bias|benchmark dataset|human evaluation|empirical evaluation|metric learning|multimodal learning|multimodal|robot learning|motion planning|control policy|continuous control|dynamical system|ordinary differential|partial differential|quantum|combinatorial optimization|integer programming|learning algorithm|embedding space|in context learning|long range|regularization|gradient flow|gaussian process|gaussian distribution|large scale|classification model|deep neural|inductive bias|image retrieval|unsupervised domain adaptation|reward function|importance sampling|random features|nonparametric|document classification|topological|random graph|neural operator|graph structure|spectral clustering|sequence prediction|network training|model selection|statistical learning|fine tuning|data distribution|robust optimization|neural architecture|linear classifier|disentanglement|information bottleneck|cross entropy|random matrix|uncertainty quantification|fair representation|decision making|human feedback|offline learning|reward shaping|regularized optimization|graph convolution|tensor decomposition|likelihood estimation|hyperparameter optimization|neural rendering|differentiable rendering|information theory|orthogonal|symmetry|equivariance|invariance|few shot learning|search algorithm|natural gradient|laplacian|density ratio|sparse recovery|random walk|recommendation system|image restoration""".split(
    "|"
)
WORDS = re.compile(r"[a-z]{2,}")
ARX = re.compile(r"(?<!\d)(\d{4}\.\d{4,5})(?:v(\d+))?")
ATOM = "{http://www.w3.org/2005/Atom}"
TERM_RX = re.compile(
    r"\b(?:" + "|".join(re.escape(t) for t in sorted(TOPICS, key=len, reverse=True)) + r")s?\b"
)
TMAX = 8
RAW = OUT / "public/search"
TOPIC_SET = frozenset(TOPICS)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def month_bounds(ident):
    if not re.fullmatch(r"\d{4}\.\d{4,5}", ident):
        raise ValueError("no modern announcement identifier")
    year = 2000 + int(ident[:2])
    month = int(ident[2:4])
    begin = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year + int(month == 12), month % 12 + 1, 1, tzinfo=timezone.utc)
    # arXiv assigns final IDs in the month of announcement. Pad the month
    # interval on both sides to cover Eastern/UTC and the daily mailing rollover.
    return begin - timedelta(days=1), end + timedelta(days=1)


def terms(text):
    norm = " ".join(WORDS.findall(text.lower()))
    out = Counter()
    for m in TERM_RX.finditer(norm):
        v = m[0]
        v = v if v in TOPICS else v[:-1]
        if v in TOPICS:
            out[v] += 1
    return out


GENERIC_TOPICS = {
    "learning algorithm",
    "neural network",
    "deep learning",
    "classification model",
    "supervised learning",
    "large scale",
    "learning rate",
    "data distribution",
    "loss function",
    "search algorithm",
}


def query_priority(t, body_counts, intro_counts):
    # This score is invariant to which other papers, venues or years are evaluated.
    return (
        (1 + log(body_counts[t]))
        * (1 + log(1 + intro_counts[t]))
        * (1 + 0.22 * t.count(" "))
        * (0.55 if t in GENERIC_TOPICS else 1)
    )


def queries():
    roster = read(OUT / "cohorts.lock.json")["papers"]
    source = anonymous_inputs()
    counts = {}
    intro_counts = {}
    blocks = {}
    domain = {}
    for p in roster:
        k = p["blind_id"]
        packet = read(OUT / "packets" / (k + ".json"))
        counter = Counter()
        lookup = defaultdict(list)
        for b in packet["blocks"]:
            if re.match(r"^\s*#*\s*(?:references|bibliography)\s*$", b["text"], re.I):
                break
            if b["kind"] in ("page", "figure", "table"):
                continue
            found = terms(b["text"])
            counter.update(found)
            for t in found:
                if len(lookup[t]) < 3:
                    lookup[t].append(b["id"])
        counts[k] = counter
        intro_counts[k] = terms(" ".join(b["text"] for b in packet["intro"]))
        blocks[k] = lookup
        domain[k] = source[k]["meta"]
    query = {}
    for p in roster:
        k = p["blind_id"]
        meta = domain[k]
        author = {normalize(a).split()[-1] for a in meta["author"].split(";") if normalize(a)}
        choices = sorted(
            (
                t
                for t in counts[k]
                if not author.intersection(t.split()) and normalize(t) != normalize(meta["title"])
            ),
            key=lambda t: (
                -query_priority(t, counts[k], intro_counts[k]),
                t,
            ),
        )
        top = choices[:5]
        if not top:
            raise ValueError("no isolated anonymous scientific query")
        if (
            normalize(meta["title"]) in normalize(" ".join(top))
            or similarity(" ".join(top[:2]), meta["title"]) >= 0.75
        ):
            top = top[1:] if len(top) > 1 else []
        if not top:
            raise ValueError("unsafe query would reveal title")
        query[k] = {"terms": top, "evidence": {t: blocks[k][t] for t in top}, "cutoff": p["deadline"]}
    write(OUT / "queries.json", query)
    return query


def api_url(params):
    return "https://export.arxiv.org/api/query?" + urlencode(params)


def atom(path):
    tree = ET.fromstring(path.read_bytes())
    out = []
    for e in tree.findall(ATOM + "entry"):
        aid = e.findtext(ATOM + "id", "")
        m = ARX.search(aid)
        if not m:
            continue
        out.append(
            {
                "id": m[1],
                "version": int(m[2] or 0),
                "title": " ".join(e.findtext(ATOM + "title", "").split()),
                "abstract": " ".join(e.findtext(ATOM + "summary", "").split()),
                "submitted": e.findtext(ATOM + "published", ""),
                "updated": e.findtext(ATOM + "updated", ""),
            }
        )
    return out


def retrieve():
    qs = read(OUT / "queries.json")
    prior = {
        s: read(OUT / (s + "-status.json")) if (OUT / (s + "-status.json")).exists() else {}
        for s in ("openalex", "arxiv-search")
    }

    def destination(k, url, service, suffix):
        old = prior[service].get(k, {})
        if old.get("url") == url and old.get("ok"):
            return OUT / old.get("raw", "public/search/" + k + suffix)
        return RAW / (k + "-" + sha(url.encode())[:12] + suffix)

    def openalex(item):
        k, q = item
        params = {
            "filter": "to_publication_date:" + q["cutoff"][:10],
            "search": " ".join(q["terms"][:2]),
            "sort": "publication_date:desc",
            "per_page": 35,
            "select": "id,display_name,doi,ids,locations",
        }
        url = "https://api.openalex.org/works?" + urlencode(params)
        path = destination(k, url, "openalex", "-oa.json")
        try:
            doc = read(fetch(url, path))
            return k, {
                "ok": True,
                "url": url,
                "raw": str(path.relative_to(OUT)),
                "n": len(doc["results"]),
            }
        except (OSError, ValueError, KeyError) as e:
            return k, {"ok": False, "url": url, "reason": str(e)[:160]}

    with ThreadPoolExecutor(3) as exe:
        oa = dict(exe.map(openalex, qs.items()))
    write(OUT / "openalex-status.json", oa)
    statuses = {}
    for k, q in sorted(qs.items()):
        date = q["cutoff"][:10].replace("-", "")
        # Sorting by submission date avoids today's citation counts and recommendations.
        fields = " AND ".join('abs:"' + t + '"' for t in q["terms"][:2])
        url = api_url(
            {
                "search_query": f"({fields}) AND submittedDate:[200701010000 TO {date}2359]",
                "max_results": 35,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
        )
        path = destination(k, url, "arxiv-search", "-ax.xml")
        try:
            if not path.exists():
                time.sleep(3.1)
            hits = atom(fetch(url, path, timeout=20))
            statuses[k] = {"ok": True, "url": url, "raw": str(path.relative_to(OUT)), "n": len(hits)}
        except (OSError, ValueError, ET.ParseError) as e:
            statuses[k] = {"ok": False, "url": url, "reason": str(e)[:160]}
    write(OUT / "arxiv-search-status.json", statuses)
    print("public search complete", len(statuses), flush=True)


def registry_slice(only=None):
    import pyarrow.parquet as pq

    listing = read(DIR / "files.json")
    for r in listing:
        if not r["path"].endswith(".parquet"):
            continue
        path = DIR / Path(r["path"]).name
        if only and path.name != only:
            continue
        if not path.exists() or path.stat().st_size != r["size"] or digest(path) != r["lfs"]["oid"]:
            raise ValueError("incomplete arXiv registry")
        yield pq.ParquetFile(path)


def identity(shard=None):
    from rapidfuzz.fuzz import ratio

    qs = read(OUT / "queries.json")
    source = anonymous_inputs()
    index = OUT / "private/identity-shards" / sha(wire([qs, "fixed-lexicon-v2", TOPICS]).encode())[:16]
    names = [Path(r["path"]).name for r in read(DIR / "files.json") if r["path"].endswith(".parquet")]
    if shard is not None and shard not in names:
        raise ValueError("unknown registry shard")
    private = {k: source[k]["meta"] for k in qs}
    families = {k: [] for k in qs}
    pairs = defaultdict(set)
    author_index = defaultdict(set)
    exact = defaultdict(set)
    for k, m in private.items():
        ts = normalize(m["title"]).split()
        exact["".join(ts)].add(k)
        for v in zip(ts, ts[1:]):
            pairs[v].add(k)
        for a in m["author"].split(";"):
            parts = normalize(a).split()
            if parts and len(parts[-1]) > 2:
                author_index[parts[-1]].add(k)
        m["nt"] = " ".join(ts)
        m["na"] = normalize(m["abstract"])
    fallback = {k: [] for k in qs}
    term_papers = defaultdict(list)
    for k, q in qs.items():
        for t in q["terms"][:4]:
            term_papers[t].append(k)
    data_seen = 0
    if shard is None:
        import subprocess, sys

        def run_one(name):
            if not (index / (name + ".json")).exists():
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-m",
                        "evaluation.fulltext_ruler.stage1",
                        "identity",
                        "--shard",
                        name,
                    ],
                    check=True,
                )

        with ThreadPoolExecutor(4) as ex:
            list(ex.map(run_one, names))
        for name in names:
            partial = read(index / (name + ".json"))
            data_seen += partial["count"]
            for k in qs:
                families[k].extend(partial["families"][k])
                fallback[k] = heapq.nlargest(16, fallback[k] + [tuple(x) for x in partial["fallback"][k]])
    if shard is not None and (index / (shard + ".json")).exists():
        return
    for file in (registry_slice(shard) if shard else ()):
        for batch in file.iter_batches(
            batch_size=1536, columns=["id", "title", "abstract", "authors", "categories", "versions"]
        ):
            for r in batch.to_pylist():
                data_seen += 1
                aid = r["id"]
                title = " ".join((r["title"] or "").split())
                abstract = " ".join((r["abstract"] or "").split())
                if not ARX.fullmatch(aid) or not title or not abstract:
                    continue
                nt = normalize(title)
                ts = nt.split()
                votes = Counter(k for pair in zip(ts, ts[1:]) for k in pairs.get(pair, ()))
                direct = exact.get("".join(ts), set())
                cats = (r["categories"] or "").split()
                tech = any(v.startswith(("cs.", "stat.", "math.", "eess.")) for v in cats)
                possible = set(direct) | {k for k, n in votes.items() if n >= 2}
                auth = Counter()
                if tech:
                    for w in set(WORDS.findall((r["authors"] or "").lower())):
                        auth.update(author_index.get(w, ()))
                    possible.update(k for k, n in auth.items() if n >= 2 or k in votes)
                if possible:
                    na = normalize(abstract)
                    for k in possible:
                        m = private[k]
                        tr = ratio(nt, m["nt"]) / 100
                        ar = ratio(na, m["na"]) / 100
                        if k not in direct and not (
                            (tr >= 0.90 and (auth[k] or ar >= 0.60))
                            or ar >= 0.90
                            or (auth[k] >= 2 and ar >= 0.73)
                        ):
                            continue
                        vv = next((v["created"] for v in r["versions"] if v["version"] == "v1"), None)
                        if vv:
                            families[k].append(
                                {
                                    "ids": ["arxiv:" + aid],
                                    "title": title,
                                    "abstract": abstract,
                                    "v1_submission": iso(parsedate_to_datetime(vv)),
                                    "title_match": round(tr, 3),
                                    "abstract_match": round(ar, 3),
                                    "category": cats[0] if cats else "",
                                }
                            )
                # Broad offline fallback: only single-version works, text relevance,
                # deterministic tie-breaking; version-specific source is checked later.
                if not tech or len(r["versions"] or []) != 1 or not ("0901" <= aid[:4] < "2409"):
                    continue
                ts_ = " ".join(WORDS.findall((title + " " + abstract).lower()))
                # A later manuscript cannot change which compound phrases match a registry record.
                hit = {v if v in TOPIC_SET else v[:-1] for v in TERM_RX.findall(ts_)}
                keys = Counter(k for t in hit for k in term_papers.get(t, ()))
                for k, n in keys.items():
                    q = qs[k]
                    if n < 2 or int(aid[:4]) >= int(q["cutoff"][2:4] + q["cutoff"][5:7]) - 100:
                        continue
                    v = (n + sum(t in nt for t in q["terms"][:4]), aid)
                    if len(fallback[k]) < 16:
                        heapq.heappush(fallback[k], v)
                    elif v > fallback[k][0]:
                        heapq.heapreplace(fallback[k], v)
        print("indexed public metadata", data_seen, flush=True)
    if shard is not None:
        write(
            index / (shard + ".json"),
            {"count": data_seen, "families": families, "fallback": fallback, "registry_revision": REV},
        )
        return
    values = {}
    for k, q in qs.items():
        m = private[k]
        fam = families[k]
        # Submission timestamp is a conservative lower bound for first public posting.
        # The monthly announcement check below can sharpen this without unsafe rounding.
        cut = instant(q["cutoff"])
        past = [
            f for f in fam if instant(f["v1_submission"]) < cut and month_bounds(f["ids"][0][6:])[0] < cut
        ]
        values[k] = {
            "family": [
                {"ids": ["forum:" + source[k]["id"]], "title": m["title"], "abstract": m["abstract"]}
            ]
            + fam,
            "earliest_lower_bound": min([f["v1_submission"] for f in past] + [q["cutoff"]]),
            "t_target_earliest": q["cutoff"],
            "preprint_status": "none_located" if not past else "needs_announcement",
            "preprint_candidates": past,
        }
    write(OUT / "private/target-families.json", values)
    write(
        OUT / "fallback-candidates.json",
        {k: [aid for _, aid in sorted(v, reverse=True)] for k, v in fallback.items()},
    )
    write(
        OUT / "registry-coverage.json",
        {"records": data_seen, "revision": REV, "verified_shards": len(list(DIR.glob("*.parquet")))},
    )


def listing_day(fam):
    from bs4 import BeautifulSoup

    aid = fam["ids"][0].split(":", 1)[1]
    cat = fam["category"]
    if not re.fullmatch(r"[\w.-]+", cat):
        return None
    month = "20" + aid[:2] + "-" + aid[2:4]
    for off in (0, 2000):
        name = OUT / "public/announcements" / f"{cat}-{aid[:4]}-{off}.html"
        try:
            if not name.exists():
                time.sleep(0.35)
            page = BeautifulSoup(
                fetch(
                    f"https://arxiv.org/list/{cat}/{month}?skip={off}&show=2000",
                    name,
                    timeout=20,
                    maxsize=20_000_000,
                ).read_bytes(),
                "html.parser",
            )
            heading = None
            for tag in page.find_all(["h3", "dt"]):
                if tag.name == "h3":
                    m = re.search(r"\b(\d{1,2} [A-Za-z]{3,9} \d{4})\b", tag.get_text(" ", strip=True))
                    if m:
                        for fmt in ("%d %b %Y", "%d %B %Y"):
                            try:
                                heading = datetime.strptime(m[1], fmt).replace(tzinfo=timezone.utc)
                                break
                            except ValueError:
                                pass
                elif heading and tag.find("a", href="/abs/" + aid):
                    return heading
            if len(page.find_all("dt")) < 2000:
                break
        except (OSError, ValueError):
            break
    return None


def evidence_of_earliest():
    raw = read(OUT / "private/target-families.json")
    qs = read(OUT / "queries.json")
    fp = digest(OUT / "private/target-families.json")
    if (OUT / "private/earliest.json").is_file():
        cached = read(OUT / "private/earliest.json")
        if set(cached) != set(qs) or any(
            v["family"] != raw[k]["family"] or v.get("families_sha256", fp) != fp
            for k, v in cached.items()
        ):
            raise ValueError("unbound target-publication evidence")
        if any("earliest_public_interval_utc" not in v for v in cached.values()):
            for k, v in cached.items():
                known = [r for r in v["announcements"] if r["state"] == "verified_prior"]
                v["families_sha256"] = fp
                v["earliest_public_interval_utc"] = [
                    v["earliest_lower_bound"],
                    min([r["upper"] for r in known] + [qs[k]["cutoff"]]),
                ]
                v["earliest_precision"] = (
                    "verified_public_by_interval"
                    if known
                    else "unresolved_boundary" if v["announcements"] else "cutoff_default_not_located"
                )
            write(OUT / "private/earliest.json", cached)
        return attach_forum_dates(cached, qs)
    for k, v in raw.items():
        cut = instant(qs[k]["cutoff"])
        bound = []
        for fam in v["preprint_candidates"]:
            aid = fam["ids"][0][6:]
            lo, hi = month_bounds(aid)
            submitted = instant(fam["v1_submission"])
            day = listing_day(fam)
            if day:
                lo = max(lo, day - timedelta(days=1))
                hi = min(hi, day + timedelta(days=1, hours=12))
            evidence = []
            # Public DOI registration is a witness to availability by this time,
            # never a claim that the earlier arXiv submission timestamp was public.
            try:
                rec = read(
                    fetch(
                        "https://api.datacite.org/dois/10.48550/arxiv." + aid,
                        OUT / "public/target-dates" / (aid + ".json"),
                        timeout=12,
                    )
                )
                obj = rec["data"]
                at = obj["attributes"]
                date = instant(at["registered"])
                if (
                    obj["id"].lower() == "10.48550/arxiv." + aid
                    and date
                    and date >= submitted
                    and at.get("state") == "findable"
                ):
                    hi = min(hi, date)
                    evidence.append({"public_doi_registered": iso(date)})
            except (ValueError, KeyError, OSError, TypeError):
                pass
            lo = max(lo, submitted)
            if hi < cut:
                state = "verified_prior"
            elif lo < cut:
                state = "boundary_uncertain"
            else:
                continue
            bound.append(
                {
                    "id": aid,
                    "lower": iso(lo),
                    "upper": iso(hi),
                    "listing_date": day.date().isoformat() if day else None,
                    "state": state,
                    "witnesses": evidence,
                }
            )
        v["announcements"] = bound
        v["earliest_lower_bound"] = min([r["lower"] for r in bound] + [qs[k]["cutoff"]])
        known = [r for r in bound if r["state"] == "verified_prior"]
        v["preprint_status"] = (
            "verified_prior" if known else "boundary_uncertain" if bound else "none_located"
        )
        # Record the earliest evidenced publication day or an explicit interval.
        v["t_target_earliest"] = min(
            [r["listing_date"] or r["upper"] for r in known], default=qs[k]["cutoff"]
        )
        v["earliest_public_interval_utc"] = [
            v["earliest_lower_bound"],
            min([r["upper"] for r in known] + [qs[k]["cutoff"]]),
        ]
        v["earliest_precision"] = (
            "verified_public_by_interval"
            if known
            else "unresolved_boundary" if bound else "cutoff_default_not_located"
        )
        v["families_sha256"] = fp
    write(OUT / "private/earliest.json", raw)
    return attach_forum_dates(raw, qs)


def attach_forum_dates(families, qs):
    path = OUT / "private/forum-coverage.json"
    if not path.exists():
        return families
    forum = read(path)
    if set(forum) != set(qs):
        raise ValueError("unbound first-public forum dates")
    for k, v in families.items():
        v.setdefault("arxiv_preprint_status", v["preprint_status"])
        witness = forum[k]
        v["public_forum_odate"] = witness.get("odate")
        if not witness["ok"] or instant(witness["odate"]) >= instant(qs[k]["cutoff"]):
            continue
        t = witness["odate"]
        lo, hi = v["earliest_public_interval_utc"]
        v["earliest_public_interval_utc"] = [min(lo, t, key=instant), min(hi, t, key=instant)]
        v["earliest_lower_bound"] = v["earliest_public_interval_utc"][0]
        v["t_target_earliest"] = v["earliest_public_interval_utc"][1]
        v["preprint_status"] = "verified_prior"
        v["earliest_precision"] = (
            "forum_timestamp"
            if v["earliest_public_interval_utc"][0] == v["t_target_earliest"]
            else "verified_public_by_interval"
        )
    write(OUT / "private/earliest.json", families)
    return families


def collect_ids(k, fallback):
    hits = defaultdict(set)
    # Bind files to their recorded URL, including after correcting a provisional cohort.
    av = read(OUT / "arxiv-search-status.json").get(k, {})
    ov = read(OUT / "openalex-status.json").get(k, {})
    a = OUT / av.get("raw", "public/search/" + k + "-ax.xml")
    o = OUT / ov.get("raw", "public/search/" + k + "-oa.json")
    if av.get("ok") and a.exists():
        for r in atom(a):
            hits[r["id"]].add("arxiv_query")
    if ov.get("ok") and o.exists():
        for r in read(o).get("results", []):
            links = [r.get("doi") or ""] + [
                p.get(f) or "" for p in r.get("locations", []) for f in ("landing_page_url", "pdf_url")
            ]
            for link in links:
                if "arxiv" in link.lower():
                    for m in ARX.finditer(link):
                        hits[m[1]].add("openalex_query")
    for aid in fallback.get(k, []):
        hits[aid].add("local_arxiv_topics")
    return hits


def versions(ids):
    result = {}
    failures = {}
    store = OUT / "public/v1-atoms"
    # Earlier warm-up groups and a final offline replay share the same raw atoms.
    for dst in sorted(store.glob("*.xml")):
        checksum = digest(dst)
        for rec in atom(dst):
            if rec["version"] == 1 and rec["updated"] == rec["submitted"]:
                result.setdefault(
                    rec["id"], rec | {"raw": str(dst.relative_to(OUT)), "raw_sha256": checksum}
                )
    wanted = set(ids)
    result = {k: v for k, v in result.items() if k in wanted}
    ids = sorted(wanted - result.keys())
    for i in range(0, len(ids), 50):
        group = ids[i : i + 50]
        key = sha(wire(group).encode())[:20]
        dst = store / (key + ".xml")
        try:
            import os

            if not dst.exists() and os.environ.get("FULLTEXT_SNAPSHOT_OFFLINE") != "1":
                time.sleep(3.1)
            rr = atom(
                fetch(
                    api_url({"id_list": ",".join(a + "v1" for a in group), "max_results": len(group)}),
                    dst,
                    timeout=45,
                )
            )
            for rec in rr:
                if rec["id"] in group and rec["version"] == 1 and rec["updated"] == rec["submitted"]:
                    result[rec["id"]] = rec | {
                        "raw": str(dst.relative_to(OUT)),
                        "raw_sha256": digest(dst),
                    }
        except (OSError, ValueError, ET.ParseError) as e:
            failures[key] = str(e)[:180]
    import os

    if os.environ.get("FULLTEXT_SNAPSHOT_OFFLINE") != "1":
        write(
            OUT / "v1-api-status.json",
            {"requested": len(wanted), "verified": len(result), "failures": failures},
        )
    return result


def overlap(doc, query, df, N, average):
    tokens = WORDS.findall((doc["title"] + " " + doc["title"] + " " + doc["abstract"]).lower())
    freq = Counter(tokens)
    dl = len(tokens)
    score = 0.0
    for w, weight in query.items():
        if freq[w]:
            idf = log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
            score += weight * idf * freq[w] * 2.2 / (freq[w] + 1.2 * (0.25 + 0.75 * dl / max(1, average)))
    return score


CONTEXT_STOP = set(
    """about across after against almost already also among analysis another approach approaches based because become before between both called cannot certain compare compared consider could demonstrate describe different directly does during each effective effects either enables especially even evidence existing experiments first focus following framework from further general generally given gives have here however improve including indeed instead introduce issue known large learning many method methods model models more most much name need often only other ours paper papers particular performance present previous problem problems proposed provide provides recent research result results same second several should show shown shows similar since some specific state still study such tasks than that their them then there therefore these they this those three through thus together under unlike used useful uses using various very well were when where whether which while with within without work works would algorithm algorithms approach approaches training figure section authors theorem table settings etal dataset datasets""".split()
)


def rank_priors(query, intro, eligible):
    """Rank against this manuscript using only candidate texts already admitted at its cutoff."""
    bags = [
        WORDS.findall((d["title"] + " " + d["title"] + " " + d["abstract"]).lower()) for d in eligible
    ]
    df = Counter(w for bag in bags for w in set(bag))
    avg = sum(map(len, bags)) / max(1, len(bags))
    vocab = Counter()
    for i, phrase in enumerate(query["terms"]):
        for w in phrase.split():
            vocab[w] += 5 / (i + 1)
    # Retain lowercase content words occurring repeatedly in the anonymous introduction.
    # Proper names, numeric references and manuscript identifiers are not query inputs.
    manuscript = Counter(
        re.findall(r"(?<![a-zA-Z])[a-z]{4,}(?![a-zA-Z])", " ".join(b["text"] for b in intro))
    )
    context = sorted(
        (
            w
            for w, n in manuscript.items()
            if n >= 2 and w not in CONTEXT_STOP and w not in vocab and 0 < df[w] < len(bags)
        ),
        key=lambda w: (-(1 + log(manuscript[w])) * log(1 + (len(bags) - df[w] + 0.5) / (df[w] + 0.5)), w),
    )[:24]
    for w in context:
        vocab[w] = 1 + min(2, log(manuscript[w]))
    ranked = []
    rejected = set()
    for d, bag in zip(eligible, bags):
        support = [w for w in context if w in bag]
        on_primary = query["terms"][0] in d["matched_terms"]
        if not on_primary and len(support) < 2:
            rejected.add(d["arxiv_id"])
            continue
        d["context_matches"] = support
        d["bm25"] = round(
            overlap(d, vocab, df, len(bags), avg)
            + sum(2 / (query["terms"].index(t) + 1) for t in d["matched_terms"]),
            6,
        )
        ranked.append(d)
    return sorted(ranked, key=lambda d: (-d["bm25"], d["arxiv_id"]))[:TMAX], rejected, context


def posthoc(text):
    return bool(
        re.search(
            r"(?i)\b(?:accepted (?:at|to|as)|camera.ready version|oral presentation at|openreview\.net/forum|decision notification|meta.review|reviewer [1234] (?:said|commented))",
            text,
        )
    )


def make_card(k, doc, q, fam, origin, refs=None):
    aid = doc["id"]
    lower, upper = month_bounds(aid)
    canonical = {
        "ids": ["arxiv:" + aid],
        "title": doc["title"],
        "abstract": doc["abstract"],
        "version_public_upper": iso(upper),
        "archived_version_verified": True,
        "outgoing_refs_resolved": False,
        "outgoing_refs": [],
    }
    existing = OUT / "public/references" / (aid + "v1.json")
    if refs is None and existing.is_file():
        refs = read(existing)
    if refs:
        canonical.update(
            outgoing_refs_resolved=refs["resolved"], outgoing_refs=list(refs.get("references", []))
        )
    for m in ARX.finditer(doc["title"] + " " + doc["abstract"]):
        canonical["outgoing_refs"].append({"ids": ["arxiv:" + m[1]]})
    text = normalize(doc["title"] + " " + doc["abstract"])
    for f in fam["family"]:
        if (
            len(normalize(f["title"]).split()) >= 4
            and normalize(f["title"]) in text
            and normalize(f["title"]) != normalize(doc["title"])
        ):
            canonical["outgoing_refs"].append({"title": f["title"]})
        if refs and any(
            normalize(f["title"]) in normalize(ref.get("raw_text", ""))
            for ref in refs.get("references", [])
            if ref.get("raw_text")
        ):
            canonical["outgoing_refs"].append({"ids": f["ids"]})
    if posthoc(doc["title"] + " " + doc["abstract"]):
        return None, "post_decision_language"
    why = exclude(canonical, fam["family"], q["cutoff"], fam["earliest_lower_bound"])
    if why:
        return None, why
    # Also detect renamed works that reorder the same title words or make small edits.
    # Apply the audit's stronger identity screen to every eligible edge, before ranking.
    from rapidfuzz.fuzz import ratio, token_sort_ratio

    title, abstract = normalize(doc["title"]), normalize(doc["abstract"])
    strongest = max(
        max(
            ratio(title, normalize(f["title"])),
            token_sort_ratio(title, normalize(f["title"])),
            ratio(abstract, normalize(f["abstract"])),
        )
        for f in fam["family"]
    )
    if strongest >= 90:
        return None, "same_work_or_near_duplicate"
    if strongest >= 75:
        return None, "ambiguous_work_identity"
    terms_here = terms(doc["title"] + " " + doc["abstract"])
    matched = [t for t in q["terms"] if t in terms_here]
    if not matched:
        return None, "no_substantive_phrase_overlap"
    return {
        "prior_work_id": "W" + sha((k + "|" + aid + "v1").encode())[:12],
        "arxiv_id": aid,
        "version": 1,
        "title": doc["title"],
        "abstract": doc["abstract"],
        "public_month": "20" + aid[:2] + "-" + aid[2:4],
        "public_upper_utc": iso(upper),
        "public_precision": "official first-announcement month, padded upper bound",
        "url": "https://arxiv.org/abs/" + aid + "v1",
        "matched_terms": matched,
        "source_blocks": sorted({b for t in matched for b in q["evidence"][t]}),
        "reference_witness": refs["source"] if refs and refs["resolved"] else None,
        "discovery": sorted(origin),
        "raw": doc["raw"],
        "raw_sha256": doc["raw_sha256"],
    }, None


def freeze(*, verify_only=False):
    qs = read(OUT / "queries.json")
    from urllib.parse import parse_qs, urlsplit

    for service in ("openalex", "arxiv-search"):
        records = read(OUT / (service + "-status.json"))
        if set(records) != set(qs):
            raise ValueError("retrieval roster changed")
        for k, q in qs.items():
            params = parse_qs(urlsplit(records[k]["url"]).query)
            phrase = q["terms"][:2]
            if service == "openalex":
                valid = (
                    params.get("search") == [" ".join(phrase)]
                    and params.get("filter") == ["to_publication_date:" + q["cutoff"][:10]]
                    and params.get("sort") == ["publication_date:desc"]
                )
            else:
                terms_ = " AND ".join('abs:"' + t + '"' for t in phrase)
                d = q["cutoff"][:10].replace("-", "")
                valid = params.get("search_query") == [
                    f"({terms_}) AND submittedDate:[200701010000 TO {d}2359]"
                ] and params.get("sortBy") == ["submittedDate"]
            if not valid:
                raise ValueError("cached search is not the locked manuscript-only query")
    fallback = read(OUT / "fallback-candidates.json")
    families = evidence_of_earliest()
    collected = {k: collect_ids(k, fallback) for k in qs}
    ids = sorted(
        {i for k, vs in collected.items() for i in vs if month_bounds(i)[1] < instant(qs[k]["cutoff"])}
    )
    docs = versions(ids)
    rows_all = {}
    rank_context = {}
    cards = {}
    reasons = Counter()
    removals = (
        read(OUT / "retrieval-audit-holds.json") if (OUT / "retrieval-audit-holds.json").exists() else {}
    )
    from .reference_check import version_refs

    for k, q in qs.items():
        eligible = []
        logrows = []
        tried = 0
        for aid, origin in sorted(collected[k].items()):
            why = None
            card = None
            if aid in removals.get(k, []):
                why = "independent_audit_hold"
            elif month_bounds(aid)[1] >= instant(q["cutoff"]):
                why = "version_or_time_unproven"
            elif aid not in docs:
                why = "no_verified_v1_abstract"
            else:
                card, why = make_card(k, docs[aid], q, families[k], origin)
                if (
                    why == "unresolved_references"
                    and tried < 2
                    and set(q["terms"]) & set(terms(docs[aid]["title"] + " " + docs[aid]["abstract"]))
                ):
                    tried += 1
                    card, why = make_card(k, docs[aid], q, families[k], origin, version_refs(aid))
            logrows.append({"id": aid, "sources": sorted(origin), "reason": why})
            if why:
                reasons[why] += 1
            if card:
                eligible.append(card)
        intro = read(OUT / "packets" / (k + ".json"))["intro"]
        cards[k], weak, rank_context[k] = rank_priors(q, intro, eligible)
        for item in logrows:
            if item["id"] in weak:
                item["reason"] = "secondary_phrase_without_manuscript_context"
        reasons["secondary_phrase_without_manuscript_context"] += len(weak)
        rows_all[k] = logrows
    artifacts = {
        "retrieval-ledger.json": rows_all,
        "rerank-terms.json": rank_context,
        "cards.json": cards,
    }
    for name, value in artifacts.items():
        if verify_only:
            if read(OUT / name) != value:
                raise ValueError("offline replay differs: " + name)
        else:
            write(OUT / name, value)
    metrics = {
        "candidates": sum(map(len, rows_all.values())),
        "reasons": dict(reasons),
        "coverage": {str(k): v for k, v in Counter(len(v) for v in cards.values()).items()},
        "sha256": digest(OUT / "cards.json"),
    }
    if verify_only:
        if read(OUT / "retrieval-counts.json") != metrics:
            raise ValueError("offline filter or coverage counts differ")
    else:
        write(OUT / "retrieval-counts.json", metrics)
    print("cards", dict(Counter(len(v) for v in cards.values())), flush=True)
