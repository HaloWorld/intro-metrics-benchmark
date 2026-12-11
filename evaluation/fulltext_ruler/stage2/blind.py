"""Private identity dictionaries are used solely for local redaction and vetoes."""

from collections import Counter
import json
import re
import subprocess
import unicodedata

from .common import OLD, ROOT, digest, papers, read
from ..retrieval import normalize
from .index import STOP

GENERIC = ("deep learning", "neural network", "large scale", "loss function", "machine learning")
LINK = re.compile(
    r"(?i)(?:https?\s*:\s*//|www\.|github\.com/|openreview\.net/|arxiv\.org/)\S+|\b[\w.+-]+@[\w.-]+\.\w+"
)
IDS = re.compile(r"(?i)(?:\barxiv\s*:\s*)?\b\d{4}\.\d{4,5}(?:v\d+)?\b|\b10\.\d{4,9}/\S+")
DECISION = re.compile(
    r"(?i)\b(?:accepted (?:at|to|as|by)|rejected (?:by|at|from)|under (?:double.blind )?review (?:at|as)|published as a conference paper|oral presentation|spotlight presentation|camera.ready|ICLR[ -]?20\d\d|decision notification|meta.review)\b"
)
CITE = re.compile(
    r"\b[A-ZÀ-Ž][\w'’\-]+(?:\s+(?:and|&|,)\s+[A-ZÀ-Ž][\w'’\-]+)?(?:\s+et\s+al\.?|\s*\(\s*(?:19|20)\d{2}[a-z]?\s*\))"
)
BOUNDARY = re.compile(
    r"(?im)^\s*#*\s*(?:(?:[a-z]|\d+)(?:[.\s]+\d+)*[.)]?\s+)?(?:references|bibliography|acknowledg(?:e)?ments|appendix|supplementary material)\s*[:.#]*\s*$"
)
RELATED = re.compile(
    r"(?i)^\s*#*\s*(?:\d+(?:\.\d+)*[.)]?\s+)?(?:related (?:work|literature)s?|prior work|previous work)\s*[:.]?\s*$"
)
SPACE = re.compile(r"\s+")
PHRASE_STOP = STOP | set(
    """each recent past work works main contribution contributions
other others additional information current different several previous general first second
third many most such particular follows following significant important effective key proposed
performance experimental extensive experiments results problem approach approaches paper
class classes example examples setting settings respect fact consider considered without
can could may must shall should would will than even their its their among per present
provide provides employ specifically obtain shown found thus also then more improve
often tend only make take one two three four all new our very between multiple
introduction aforementioned promising strong common straightforward well fact however
state art major standard useful learn learns simple typically popular literature""".split()
)
ATTRIBUTION = re.compile(
    r"\b[A-Z][\w’'\-]+(?:\s+(?:and|&)\s+[A-Z][\w’'\-]+)?\s*(?:et\s+al\.?\s*)?\[citation\]"
)


def deaccent(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def identities():
    fam = read(OLD / "private/earliest.json")
    years = {p["blind_id"]: int(p["deadline"][:4]) for p in papers()}
    roster = set(years)
    forums = {
        v[6:]: k
        for k, f in fam.items()
        if k in roster
        for x in f["family"]
        for v in x["ids"]
        if v.startswith("forum:")
    }
    data = {
        k: {
            "titles": {a["title"] for a in fam[k]["family"]},
            "names": set(),
            "cutoff_year": years[k],
            "identifiers": {x.split(":", 1)[-1] for a in fam[k]["family"] for x in a["ids"]},
        }
        for k in roster
    }
    found = set()
    for year in (2023, 2025):
        path = ROOT / f"local/historical400/work/cp-iclr{year}.zst"
        with subprocess.Popen(["zstd", "-qdc", str(path)], stdout=subprocess.PIPE) as proc:
            for line in proc.stdout:
                r = json.loads(line)
                k = forums.get(r.get("id"))
                if not k:
                    continue
                data[k]["titles"].add(r["title"])
                for name in r["author"].split(";"):
                    bits = normalize(deaccent(name)).split()
                    if bits:
                        data[k]["names"].add(bits[-1])
                        # Handle hyphenated / non-ASCII surname forms as written.
                        raw = name.strip().rsplit(" ", 1)[-1]
                        data[k]["names"].add(raw.casefold())
                if r["author"].strip():
                    found.add(k)
            if proc.wait():
                raise ValueError("private local identity lookup failed")
    if found != roster:
        raise ValueError("incomplete private name veto set")
    return data


def title_overlap(s, title):
    from rapidfuzz.fuzz import ratio, token_sort_ratio

    a, b = normalize(s), normalize(title)
    if not a or not b:
        return False
    if b in a and len(b.split()) >= 2:
        return True
    if max(ratio(a, b), token_sort_ratio(a, b)) >= 75:
        return True
    # Discover a near-title inside otherwise long text, using title-sized windows.
    words = a.split()
    terms = b.split()
    n = len(terms)
    if n >= 3 and len(words) > n:
        starts = {i - j for i, w in enumerate(words) for j, t in enumerate(terms) if w == t and i >= j}
        for i in starts:
            part = " ".join(words[i : i + n])
            if len(part.split()) >= n - 1 and max(ratio(part, b), token_sort_ratio(part, b)) >= 75:
                return True
    return False


def risk(s, identity, generic=False):
    if not isinstance(s, str) or not s.strip():
        return "empty"
    norm = normalize(deaccent(s))
    if LINK.search(s) or IDS.search(s) or DECISION.search(s) or CITE.search(s):
        return "identifier_or_attribution"
    if any(v.casefold() in s.casefold() for v in identity["identifiers"]):
        return "target_id"
    if any(
        re.search(r"(?<!\w)" + re.escape(normalize(deaccent(n))) + r"(?!\w)", norm)
        for n in identity["names"]
        if normalize(deaccent(n))
    ):
        return "author_surname"
    if any(title_overlap(s, t) for t in identity["titles"]):
        return "title_overlap"
    if generic and any(re.search(r"\b" + g + r"s?\b", norm) for g in GENERIC):
        return "generic_phrase"
    return None


def clean_text(s, identity):
    s = LINK.sub(" [URL] ", s)
    s = IDS.sub(" [identifier] ", s)
    s = re.sub(r"\([^()]{0,320}(?:19|20)\d{2}[a-z]?[^()]{0,320}\)", " [citation] ", s)
    s = CITE.sub(" [citation] ", s)
    for v in identity["identifiers"]:
        s = re.sub(re.escape(v), " [identifier] ", s, flags=re.I)
    s = deaccent(s)
    for name in sorted(identity["names"], key=len, reverse=True):
        n = deaccent(name)
        if n:
            s = re.sub(r"(?<!\w)" + re.escape(n) + r"(?!\w)", " [redacted] ", s, flags=re.I)
    parts = re.split(r"(?<=[.!?])\s+|\n+", s)
    return " ".join(t.strip() for t in parts if t.strip() and not risk(t, identity))


def anonymous_packet(p, identity):
    path = OLD / "packets" / (p["blind_id"] + ".json")
    if digest(path) != p["packet_sha256"]:
        raise ValueError("packet lock mismatch")
    packet = read(path)
    # Archived target identity is not used as model input. Only named blind sections.
    intro = []
    related = []
    for b in packet["intro"]:
        s = b["text"]
        boundary = BOUNDARY.search(s)
        if boundary:
            s = s[: boundary.start()]
        intro.append(clean_text(s, identity))
        if boundary:
            break
    inside = False
    for b in packet["blocks"]:
        s = b["text"]
        if BOUNDARY.search(s):
            break
        if RELATED.fullmatch(s):
            inside = True
            continue
        if b["kind"] == "heading":
            inside = False
        if inside and b["kind"] in ("paragraph", "text", "list"):
            related.append(clean_text(s, identity))

    def bounded(parts, limit):
        joined = SPACE.sub(" ", " ".join(parts)).strip()[:limit]
        if not joined or not risk(joined, identity):
            return joined
        kept = ""
        for sentence in re.split(r"(?<=[.!?])\s+", joined):
            candidate = (kept + " " + sentence).strip()
            if candidate and not risk(candidate, identity):
                kept = candidate
        return kept

    a = bounded(intro, 7800)
    b = bounded(related, 2800)
    return {"introduction": a, **({"related_work": b} if b else {})}


def fallback(material, ident):
    intro = ATTRIBUTION.sub("[citation]", material.get("introduction", ""))
    s = ATTRIBUTION.sub("[citation]", " ".join(material.values()))
    sentences = [
        x.strip()
        for x in re.split(r"(?<=[.?!])\s+", intro)
        if 45 <= len(x.strip()) <= 550 and not risk(x, ident)
    ]

    def sentence_key(x):
        focus = re.search(
            r"\bwe (?:approach|address|analy[sz]e|ask|characteri[sz]e|compare|construct|derive|develop|design|estimate|evaluate|examine|explore|focus|formalize|identify|introduce|investigate|measure|present|propose|prove|quantify|revisit|show|study|test|train|use)\b",
            x,
            re.I,
        )
        anchored = re.search(
            r"\b(?:here,? we|in this (?:paper|work|study)|our (?:approach|framework|method|analysis|goal)|we (?:propose|introduce|investigate|design|derive|develop|study|characterize))\b",
            x,
            re.I,
        )
        vague = re.search(
            r"extensive experiments|builds on literature|main contributions are|organized as follows|in recent years|rise to popularity|our work is related",
            x,
            re.I,
        )
        contrast = re.search(r"\b(?:using|by|via|under|against|compared|whether|where)\b", x, re.I)
        score = (
            6 * bool(focus)
            + 4 * bool(anchored)
            + 2 * bool(contrast)
            + 2 * x.endswith("?")
            - 7 * bool(vague)
        )
        return (-score, s.find(x))

    sentences.sort(key=sentence_key)
    summary = " ".join(sentences[:2])
    if not summary or risk(summary, ident):
        summary = next(iter(sentences), "")
    freq = Counter()
    for clause in re.split(
        r"[^a-zA-Z0-9 -]|\s+(?:and|with|for|using|of|that|which|the|in|to|we|our|a|an|is|as|by|from|on)\s+",
        s.lower(),
    ):
        ws = re.findall(r"[a-z][a-z0-9-]{1,}", clause)
        for n in (3, 2):
            for i in range(len(ws) - n + 1):
                w = ws[i : i + n]
                phrase = " ".join(w)
                if any(
                    x in PHRASE_STOP or x in {"redacted", "citation", "identifier", "url"} for x in w
                ):
                    continue
                freq[phrase] += 1
    selected = []
    # A repeated technical name or hyphenated object beats a stock noun phrase.
    acronyms = {
        w.lower() for w in re.findall(r"\b(?:[A-Z]{2,}[a-zA-Z0-9-]*|[a-z]+[A-Z][A-Za-z0-9]*)\b", s)
    }
    stock = {
        "computer vision",
        "natural language",
        "artificial intelligence",
        "high performance",
        "human intelligence",
    }

    def phrase_key(q):
        ws = q.split()
        value = (min(5, freq[q]) + 3.5 * (q in summary.lower())) * (
            1 + 0.45 * bool(acronyms.intersection(ws)) + 0.4 * ("-" in q) + 0.20 * (len(ws) == 3)
        )
        if q in stock:
            value *= 0.15
        return (-value, -len(ws), q)

    for phrase in sorted(freq, key=phrase_key):
        if (
            not risk(phrase, ident, True)
            and not risk(" ".join(selected + [phrase]), ident)
            and not any(phrase in x or x in phrase for x in selected)
        ):
            selected.append(phrase)
        if len(selected) == 5:
            break
    if not summary:
        summary = ". ".join(selected)
    return {"problem_summary": summary, "specific_queries": selected, "cited_baselines": []}
