"""Verify the two text splits and their source-page references without a network connection."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import parse_qs, urlsplit

DATA = Path(__file__).resolve().parents[1] / "data" / "benchmark"
RANKS = ("A", "B", "C", "outside")
YEARS = (2023, 2024, 2025)

def require(condition, message):
    if not condition:
        raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def title_key(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s).casefold() if c.isalnum())

def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

def verify_reviewed_columns(layout):
    reviewed = json.loads((DATA / "dev-columns.json").read_text(encoding="utf-8"))
    for paper_id, review in reviewed.items():
        paper = layout[paper_id]
        require(paper["source_sha256"] == review["source_sha256"], f"{paper_id}: column review is for a different PDF")
        lines = iter(paper["lines"])
        for column in review["columns"]:
            x0, y0, x1, y1 = column["bbox"]
            last_top = y0
            for _ in range(column["line_count"]):
                line = next(lines, None)
                require(line is not None, f"{paper_id}: missing lines in reviewed column")
                page, _, (left, top, right, bottom) = line
                require(page == column["page"] and x0 <= left <= right <= x1 and last_top <= top <= bottom <= y1,
                        f"{paper_id}: line outside reviewed column or out of reading order")
                last_top = top
        require(next(lines, None) is None, f"{paper_id}: extra lines after reviewed columns")
        text = (DATA / "dev" / (paper_id + ".txt")).read_text(encoding="utf-8").splitlines()
        require(text[-1] == review["last_line"], f"{paper_id}: wrong end of introduction")

def verify(pdf_directory=None, dev_only=False):
    catalog = json.loads((DATA / "sampling/venues.json").read_text())
    venues = {("outside" if v["rank"] == "O" else v["rank"], v["area"] + 1, v["series"], v["venue"])
              for v in catalog["venues"]}
    exclusions = json.loads((DATA / "sampling/historical-exclusions.json").read_text())
    titles = set(exclusions["title_sha256"])
    dois = set(exclusions["doi_sha256"])
    pdfs = set(exclusions["known_pdf_sha256"])
    arxiv = set(exclusions["known_arxiv_ids"])
    forums = set(exclusions["known_forum_ids"])
    seen_keys, seen_text, seen_ids = set(), set(), set()
    split_rows = {}
    for split, per_cell in (("dev", 1), ("test", 5)):
        if dev_only and split == "test":
            continue
        rows = records(DATA / (split + ".jsonl"))
        split_rows[split] = rows
        counts = Counter()
        paths = set()
        for r in rows:
            i = r["id"]
            local = f"{split}/{i}.txt"
            require(r["split"] == split and r["txt"] == local and i not in seen_ids, f"{i}: invalid ID or split")
            seen_ids.add(i)
            body = (DATA / local).read_bytes()
            lines = body.decode("utf-8").splitlines()
            require(sha(body) == r["txt_sha256"] and len(lines) >= 5 and "\x00" not in body.decode(), f"{i}: invalid TXT")
            require(title_key(lines[0]) == title_key(r["heading"]) and r["next_heading"].strip(), f"{i}: section boundaries")
            picture_map = {0x2400 + n: chr(n) for n in range(32) if n not in (9, 10)}
            picture_map[0x2421] = chr(127)
            decoded = body.decode("utf-8")
            require(sum(ord(c) in picture_map for c in decoded) == r["visible_control_glyphs"] and
                    sha(decoded.translate(picture_map).encode()) == r["extracted_txt_sha256"], f"{i}: extraction cannot be restored")
            title = sha(title_key(r["title"]).encode())
            doi = sha((r.get("doi") or "").lower().removeprefix("https://doi.org/").encode())
            require(title not in titles and (not r.get("doi") or doi not in dois), f"{i}: duplicate work or historical title/DOI")
            require(r["dblp_key"] not in seen_keys and r["txt_sha256"] not in seen_text, f"{i}: duplicate DBLP or text")
            titles.add(title)
            if r.get("doi"):
                dois.add(doi)
            seen_keys.add(r["dblp_key"])
            seen_text.add(r["txt_sha256"])
            paths.add(local)
            s = r["source"]
            require(s["url"].startswith(("https://", "http://")) and s["version"] and r["authors"], f"{i}: missing source")
            require(re.fullmatch(r"[0-9a-f]{64}", s["sha256"]) and s["sha256"] not in pdfs, f"{i}: invalid or shared PDF")
            pdfs.add(s["sha256"])
            work_arxiv, work_forums = set(), set()
            for url in (s["url"], s["resolved_url"]):
                u = urlsplit(url)
                if (u.hostname or "").lower().endswith("arxiv.org"):
                    m = re.search(r"/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?$", u.path)
                    if m:
                        work_arxiv.add(m[1])
                if (u.hostname or "").lower() == "openreview.net":
                    work_forums.update(parse_qs(u.query).get("id", []))
            require(not (arxiv & work_arxiv or forums & work_forums), f"{i}: repeated source identifier")
            arxiv.update(work_arxiv)
            forums.update(work_forums)
            if pdf_directory is not None:
                p = pdf_directory / (i + ".pdf")
                require(p.is_file() and sha(p.read_bytes()) == s["sha256"], f"{i}: original PDF missing or changed")
            spans = r["txt_lines_by_pdf_page"]
            require(spans and [span[0] for span in spans] == r["intro_pages"], f"{i}: page map")
            line_number = 1
            last_page = 0
            for page, first, last in spans:
                require(last_page < page <= s["pages"] and first == line_number and first <= last, f"{i}: invalid span")
                last_page, line_number = page, last + 1
            require(line_number == len(lines) + 1, f"{i}: unmapped TXT lines")
            for pages in r["caption_pages"].values():
                require(pages and all(1 <= p <= s["pages"] for p in pages), f"{i}: invalid caption page")
            missing = set(r["figure_table_mentions"]) - set(r["caption_pages"])
            require(missing == set(r["unlocated_mentions"]), f"{i}: missing figure/table label")
            require((r["rank"], r["area_index"], r["venue_series"], r["venue"]) in venues and
                    catalog["areas"][r["area_index"] - 1] == r["area"], f"{i}: venue or area outside catalog")
            if split == "dev":
                if r.get("reviews"):
                    reviews = json.loads((DATA / r["reviews"]).read_text())
                    require(sum(note["venue_relation"] == "sampled_venue" for note in reviews) ==
                            r["sampled_venue_reviews"], f"{i}: review count")
                    require(len(reviews) == r["sampled_venue_reviews"] + r["other_submission_reviews"], f"{i}: review provenance")
                if r.get("alignments"):
                    require((DATA / r["alignments"]).is_file(), f"{i}: missing alignment")
            else:
                require(r["review_status"] == "not_collected" and not r.get("reviews") and "score" not in r, f"{i}: unexpected test labels")
            counts[r["rank"], r["area_index"], r["year"]] += 1
        expected = {(rank, area, year): per_cell for rank in RANKS for area in range(1, 11) for year in YEARS}
        require(counts == expected, split + ": incomplete stratum counts")
        require(paths == {str(p.relative_to(DATA)) for p in (DATA / split).glob("*.txt")}, split + ": unexpected TXT files")
    with gzip.open(DATA / "dev-layout.jsonl.gz", "rt", encoding="utf-8") as stream:
        layout = {r["id"]: r for r in map(json.loads, stream)}
    dev = split_rows["dev"]
    require(set(layout) == {r["id"] for r in dev}, "missing development layout")
    for r in dev:
        require(layout[r["id"]]["source_sha256"] == r["source"]["sha256"] and
                len(layout[r["id"]]["lines"]) == r["txt_lines_by_pdf_page"][-1][2], r["id"] + ": layout mismatch")
    verify_reviewed_columns(layout)
    if dev_only:
        return split_rows
    decisions = records(DATA / "sampling/test-draw.jsonl")
    accepted = Counter((row["cell"], row["position"], row["dblp_key"]) for row in decisions if row["result"] == "accepted")
    expected = Counter((r["id"][2:-3], r["draw_position"], r["dblp_key"]) for r in split_rows["test"])
    require(accepted == expected, "test draw does not agree with manifest")
    require(not any(p.suffix.lower() == ".pdf" for p in DATA.rglob("*")), "a PDF was added to the text dataset")
    return split_rows

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-directory", type=Path, help="also hash the local originals, named <manifest ID>.pdf")
    parser.add_argument("--dev-only", action="store_true", help="verify development records without opening the frozen split")
    args = parser.parse_args()
    try:
        result = verify(args.pdf_directory, dev_only=args.dev_only)
    except (KeyError, OSError, ValueError) as error:
        sys.exit(f"Verification failed: {error}")
    for split, rows in result.items():
        print(f"{split}: {len(rows)} verified TXT files, {len({r['venue_series'] for r in rows})} conference series")
    if args.dev_only:
        print("Verified 120 development strata, source/page maps and historical exclusions.")
    else:
        print("Verified 120 strata, source/page maps, split separation, historical exclusions, and the test draw.")
