"""Offline feasibility check on synthetic metadata. No HTTP, embeddings or model."""
from datetime import datetime
from difflib import SequenceMatcher
import re
import unicodedata


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def similarity(a, b):
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def instant(text):
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z","+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo is not None else None


def exclude(candidate, target_family, cutoff, target_earliest=None):
    """Input dates are verified upper bounds on public availability of exact bytes."""
    stop = instant(cutoff)
    if not stop:
        raise ValueError("exact timezone-aware cutoff required")
    earliest = instant(target_earliest) if target_earliest else None
    if target_earliest and (earliest is None or earliest > stop):
        raise ValueError("invalid earliest target time")
    if not target_family or any(not t.get("ids") or not t.get("title") or not t.get("abstract") for t in target_family):
        return "incomplete_target_family"
    upper = instant(candidate.get("version_public_upper"))
    if not upper or upper >= stop or not candidate.get("archived_version_verified"):
        return "version_or_time_unproven"
    if not candidate.get("ids") or not candidate.get("title") or not candidate.get("abstract"):
        return "incomplete_metadata"
    strongest_match = 0.0
    for target in target_family:
        if set(candidate["ids"]) & set(target["ids"]):
            return "same_work_or_near_duplicate"
        strongest_match = max(strongest_match, close_similarity(candidate["title"], target["title"]),
                              close_similarity(candidate["abstract"], target["abstract"]))
    if strongest_match >= .90:
        return "same_work_or_near_duplicate"
    if strongest_match >= .75:
        return "ambiguous_work_identity"
    needs_refs = earliest is None or upper >= earliest
    references = candidate.get("outgoing_refs")
    if not isinstance(references, list):
        references = []
        if needs_refs:
            return "unresolved_references"
    uncertain = False
    for ref in references:
        if not ref.get("ids") and not ref.get("title"):
            uncertain = True
            continue
        for target in target_family:
            title_match = close_similarity(ref.get("title",""),target["title"])
            if set(ref.get("ids", [])) & set(target["ids"]) or title_match >= .90:
                return "cites_target"
            if title_match >= .75:
                uncertain = True
    if needs_refs and (uncertain or not candidate.get("outgoing_refs_resolved")):
        return "unresolved_references"
    return None


def close_similarity(a,b):
    # LCS is an upper bound on difflib's matching blocks. The fast path cannot
    # change a threshold decision; exact difflib semantics remain at the cutoffs.
    try:
        from rapidfuzz.fuzz import ratio
    except ImportError:
        return similarity(a,b)
    if ratio(normalize(a),normalize(b),score_cutoff=75)<75:return 0.
    return similarity(a,b)


def fixture():
    target = [{"ids":["work:T"],"title":"A sample study of folded paper",
               "abstract":"An illustrative abstract about folded paper and its properties."}]
    candidate = dict(ids=["work:R"],title="Earlier measurements",abstract="Earlier generic measurements.",
                     version_public_upper="2020-01-01T00:00:00Z",archived_version_verified=True,
                     outgoing_refs_resolved=True,outgoing_refs=[])
    cutoff = "2021-01-01T00:00:00Z"
    variants = {"prior":{}, "boundary":{"version_public_upper":cutoff},
                "year_only":{"version_public_upper":"2020"}, "unknown_version":{"archived_version_verified":False},
                "self_id":{"ids":["work:T"]}, "renamed":{"abstract":target[0]["abstract"]},
                "variant_title":{"title":"A sample study of folded papers"},
                "ambiguous_title":{"title":"New sample study of folded sheets"},
                "later_revision":{"version_public_upper":"2022-01-01T00:00:00Z"},
                "cites_preprint":{"outgoing_refs":[{"ids":["work:T"]}]},
                "unknown_references":{"outgoing_refs_resolved":False}}
    return {k:exclude(candidate | change, target, cutoff) or "eligible" for k,change in variants.items()}


SOURCES = {
    "Stanford technical overview":"https://paperreview.ai/tech-overview",
    "Stanford public intake":"https://paperreview.ai/",
    "arXiv API":"https://info.arxiv.org/help/api/user-manual.html",
    "arXiv announcement":"https://info.arxiv.org/help/availability.html",
    "OpenAlex filters":"https://help.openalex.org/api/filtering/",
    "OpenAlex dates":"https://help.openalex.org/data/works/attributes/",
    "OpenAlex free allowance":"https://help.openalex.org/access/pricing/",
    "Semantic Scholar Academic Graph":"https://api.semanticscholar.org/api-docs",
}
