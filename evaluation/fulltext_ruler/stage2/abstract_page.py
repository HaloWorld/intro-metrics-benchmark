"""Verify the displayed v1 on an official arXiv abstract page, including older ID formats."""

from email.utils import parsedate_to_datetime
import re
from .common import OUT
from .index import ARX, atom_rows


def records(path):
    if path.suffix == ".xml":
        yield from atom_rows(path)
        return
    from bs4 import BeautifulSoup

    aid = path.relative_to(OUT / "public/abs-v1").as_posix().removesuffix("v1.html")
    if not ARX.fullmatch(aid):
        return
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    meta = soup.find("meta", attrs={"name": "citation_arxiv_id"})
    if not meta or meta.get("content", "").removeprefix("arXiv:") != aid:
        return
    history = soup.select_one(".submission-history")
    if not history:
        return
    versions = {}
    for element in history.select("strong"):
        match = re.fullmatch(r"\[v(\d+)\]", element.get_text(strip=True))
        if match:
            versions[int(match[1])] = element
    if not versions or 1 not in versions:
        return
    # The displayed version alone is plain. All other histories link to their
    # own precise /abs/{id}vN. A latest-page redirect therefore fails closed.
    for number, element in versions.items():
        link = element.find("a") or element.find_parent("a")
        if number == 1 and link:
            return
        if number != 1 and (
            not link or not link.get("href", "").endswith("/abs/" + aid + "v" + str(number))
        ):
            return
    dateline = soup.select_one(".dateline")
    if len(versions) > 1 and (
        not dateline or "this version" not in dateline.get_text(" ", strip=True).lower()
    ):
        return
    timestamp = str(versions[1].next_sibling or "").split("(")[0].strip()
    try:
        dt = parsedate_to_datetime(timestamp)
        if not dt or not dt.tzinfo:
            return
    except (ValueError, TypeError):
        return

    def field(node):
        if not node:
            return ""
        label = node.select_one(".descriptor")
        if label:
            label.decompose()
        return " ".join(node.stripped_strings)

    title = field(soup.select_one("h1.title"))
    abstract = field(soup.select_one("blockquote.abstract"))
    subjects = soup.select_one(".tablecell.subjects")
    cats = (
        re.findall(r"\(([A-Za-z][A-Za-z.-]+)\)", subjects.get_text(" ", strip=True)) if subjects else []
    )
    if title and abstract and cats:
        yield {
            "id": aid,
            "title": title,
            "abstract": abstract,
            "categories": " ".join(cats),
            "published": dt.isoformat().replace("+00:00", "Z"),
        }
