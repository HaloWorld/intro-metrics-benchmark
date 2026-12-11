"""Independent checks on version-pinned reference sections and announcement dates."""

from collections import defaultdict
from datetime import timedelta
import re
from .common import OUT, read, sha, wire, write
from .public_data import fetch
from ..data import digest
from ..retrieval import normalize


def version_refs(aid):
    """Structured LaTeXML bibliography only. An incomplete PDF list cannot prove resolution."""
    from bs4 import BeautifulSoup

    cache = OUT / "public/references" / (aid + "v1.json")
    if cache.exists():
        return read(cache)
    result = {"resolved": False, "references": [], "source": None}
    try:
        raw = fetch(
            "https://arxiv.org/html/" + aid + "v1",
            OUT / "public/prior-html" / (aid + "v1.html"),
            timeout=14,
            maxsize=14_000_000,
        )
        soup = BeautifulSoup(raw.read_bytes(), "html.parser")
        canon = soup.find("link", rel="canonical")
        mt = soup.find("meta", attrs={"name": "citation_arxiv_id"})
        # Require a positive version marker, including official persistent links.
        hrefs = [a.get("href", "") for a in soup.find_all("a", href=True)[:90]]
        marker = aid + "v1"
        if (
            marker not in str(canon)
            and marker not in str(mt)
            and not any("/" + marker in h for h in hrefs)
        ):
            raise ValueError("version marker missing")
        entries = soup.select("li.ltx_bibitem")
        parsed = []
        complete = True
        if not entries:
            raise ValueError("no structured bibliography")
        for item in entries:
            title = item.select_one(".ltx_bib_title, .ltx_title, .ltx_bib_article_title")
            ids = [
                "arxiv:" + v
                for v in re.findall(
                    r"(?:arxiv[:./ ]+|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})", str(item), re.I
                )
            ]
            full = " ".join(item.stripped_strings)
            if not full or not (ids or title):
                complete = False
            parsed.append(
                {
                    "title": title.get_text(" ", strip=True) if title else "",
                    "ids": sorted(set(ids)),
                    "raw_text": full,
                }
            )
        result = {
            "resolved": complete,
            "references": parsed,
            "source": str(raw.relative_to(OUT)),
            "sha256": digest(raw),
        }
        if not complete:
            result["reason"] = "at least one reference lacks a parsed title or identifier"
    except (OSError, ValueError) as exc:
        result["reason"] = str(exc)[:180]
    write(cache, result)
    return result


def audit_pdf(aid):
    import pymupdf

    p = OUT / "public/prior-pdf" / (aid + "v1.pdf")
    try:
        fetch("https://arxiv.org/pdf/" + aid + "v1", p, timeout=40, maxsize=32_000_000)
        with pymupdf.open(p) as doc:
            if not doc.is_pdf:
                raise ValueError("not a PDF")
            text = "\n".join(page.get_text(sort=True) for page in doc)
            if len(text) < 1200:
                raise ValueError("unreadable versioned PDF")
            return {
                "available": True,
                "raw": str(p.relative_to(OUT)),
                "sha256": digest(p),
                "pages": len(doc),
            }, text
    except (OSError, RuntimeError, ValueError) as e:
        return {"available": False, "reason": str(e)[:160]}, ""


def target_hit(text, family):
    n = normalize(text)
    compact = n.replace(" ", "")
    from rapidfuzz.fuzz import partial_ratio

    for f in family:
        title = normalize(f["title"])
        if len(title.split()) >= 4 and (title in n or title.replace(" ", "") in compact):
            return "target_title_in_version"
        if (
            len(title.split()) >= 6
            and len(n) > len(title)
            and partial_ratio(title, n, score_cutoff=94) >= 94
        ):
            return "near_target_title_in_version"
        for ident in f["ids"]:
            if ident.startswith("arxiv:") and ident[6:] in text:
                return "target_id_in_version"
    return None
