"""Post-score attribution from pair reversals and six predetermined historical papers."""

import argparse
from collections import defaultdict
import json
import re
from statistics import fmean
from urllib.parse import parse_qs, urlsplit
from files import DATA, LOCAL, ROOT, checked, digest, dump, jsonl, read_rows
from formal import folder
from fetch import SOURCES
from pilot import DIMS

EDITION = "iclr-2026"
BASE = folder(EDITION)
CASE_DIR = LOCAL / "formal-cases-2026"
REVIEW_FILE = "iclr26-early-reviews.parquet"


def reversals(rows):
    rows = [r for r in rows if r["pair_contribution"] is not None]
    groups = defaultdict(list)
    for r in rows:
        groups[r["grade"]].append(r)
    lo, hi = sorted(groups)
    strata = defaultdict(list)
    for h in groups[hi]:
        for low in groups[lo]:

            def credit(k):
                return float(h[k] > low[k]) + 0.5 * float(h[k] == low[k])

            diff = credit("structured") - credit("direct")
            category = "improved" if diff > 0 else "worsened" if diff < 0 else "same"
            gaps = [
                a - b
                for a, b in zip(
                    h["structured_check"]["levels"],
                    low["structured_check"]["levels"],
                    strict=True,
                )
            ]
            strata[category].append(
                (gaps, diff, credit("human"), credit("structured"), credit("direct"))
            )
    return {
        k: dict(
            pairs=len(v),
            net_pair_credit=sum(x[1] for x in v),
            mean_dimension_difference={
                d: fmean(x[0][j] for x in v) for j, d in enumerate(DIMS)
            },
            mean_correct_credit={
                m: fmean(x[i] for x in v)
                for i, m in enumerate(("human", "structured", "direct"), 2)
            },
        )
        for k, v in strata.items()
    }


def case_materials():
    import fitz
    import pyarrow.parquet as pq

    results = json.loads((BASE / "results.json").read_bytes())
    chosen = {r["id"]: r for r in results["case_selection"]}
    src = DATA / EDITION
    roster = {
        r["id"]: r for r in read_rows(src / "roster.jsonl.gz") if r["id"] in chosen
    }
    by = {r["blind_id"]: r for r in read_rows(src / "inputs.jsonl.gz")}
    review_file = checked(LOCAL / "sources" / REVIEW_FILE, SOURCES[REVIEW_FILE][2])
    rs = {}
    for b in pq.ParquetFile(review_file).iter_batches(columns=["url", "reviews"]):
        for p in b.to_pylist():
            k = parse_qs(urlsplit(p["url"]).query).get("id", [None])[0]
            if k in chosen:
                if k in rs:
                    raise ValueError("duplicate case in early snapshot")
                rs[k] = p["reviews"]
    for k, r in roster.items():
        pdf = checked(
            ROOT / "local/peer-tier-benchmark/margin/pdf" / (k + ".pdf"),
            r["version_sha256"],
        )
        with fitz.open(pdf) as doc:
            pages = []
            for page in doc:
                blocks = [
                    b[4]
                    for b in page.get_text("blocks", sort=True)
                    if len(b) > 6
                    and b[6] == 0
                    and not all(
                        re.fullmatch(r"\s*\d{1,4}\s*", line)
                        for line in b[4].splitlines()
                    )
                ]
                text = "\n".join(blocks).replace("\u00ad", "")
                pages.append(
                    re.sub(
                        r"\s+", " ", re.sub(r"(?<=\w)-\s*\n(?=[a-z])", "", text)
                    ).strip()
                )
        record = dict(
            id=k,
            anonymous_introduction=by[r["blind_id"]]["introduction"],
            reviews=rs.get(k, []),
            pages=pages,
            version_sha256=r["version_sha256"],
            intro_sha256=r["content_sha256"],
            end_heading=r["locator"]["end"],
        )
        dump(CASE_DIR / (k + ".json"), record)
    print(
        "Prepared original pages and early reviews for",
        len(chosen),
        "preselected cases",
    )


def excerpt(text, quote):
    if not quote or text.count(quote) != 1:
        raise ValueError("ambiguous or missing quotation: " + quote[:60])
    pos = text.index(quote)
    return dict(
        quote=quote, span=[pos, pos + len(quote)], field_sha256=digest(text.encode())
    )


def verify_cases(source=False):
    case_ids = json.loads((BASE / "results.json").read_bytes())["case_selection"]
    notes = json.loads((BASE / "case_notes.json").read_bytes())
    if [r["id"] for r in notes] != [r["id"] for r in case_ids]:
        raise ValueError("case selection drift")
    archived = BASE / "case_evidence.jsonl.gz"
    if source:
        out = []
        for n in notes:
            k = n["id"]
            src = json.loads((CASE_DIR / (k + ".json")).read_bytes())
            entry = dict(
                id=k,
                intro=excerpt(src["anonymous_introduction"], n["intro_quote"]),
                version_sha256=src["version_sha256"],
                scope=n["visibility"],
            )
            if n.get("review_quote"):
                row = next(
                    r for r in src["reviews"] if r["review_id"] == n["review_id"]
                )
                entry["review"] = dict(
                    **excerpt(row[n["review_field"]], n["review_quote"]),
                    note_id=n["review_id"],
                    field=n["review_field"],
                    source="https://openreview.net/forum?id="
                    + k
                    + "&noteId="
                    + n["review_id"],
                    source_archive=SOURCES[REVIEW_FILE][0],
                    source_sha256=SOURCES[REVIEW_FILE][2],
                )
            if n.get("page_quote"):
                p = n["page"]
                entry["page"] = dict(
                    **excerpt(src["pages"][p - 1], n["page_quote"]),
                    page=p,
                    source_version_sha256=src["version_sha256"],
                )
            out.append(entry)
        jsonl(archived, out)
    out = read_rows(archived)
    if [r["id"] for r in out] != [n["id"] for n in notes]:
        raise ValueError("citation rows missing or reordered")
    registry = {r["id"]: r for r in read_rows(DATA / EDITION / "roster.jsonl.gz")}
    body = {
        r["blind_id"]: r["introduction"]
        for r in read_rows(DATA / EDITION / "inputs.jsonl.gz")
    }
    for n, e in zip(notes, out, strict=True):
        k = n["id"]
        r = registry[k]
        if (
            e["intro"] != excerpt(body[r["blind_id"]], n["intro_quote"])
            or e["version_sha256"] != r["version_sha256"]
        ):
            raise ValueError("case input source drift")
        for kind in ("review", "page"):
            if n.get(kind + "_quote") and (
                n[kind + "_quote"] != e[kind]["quote"]
                or e[kind]["span"][1] - e[kind]["span"][0] != len(e[kind]["quote"])
            ):
                raise ValueError("case citation changed")
        if n["visibility"] not in {"引言已有", "需要后文", "两者均有", "证据不足"}:
            raise ValueError("unknown attribution category")
    print("Verified", len(out), "case records")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "pairs", "verify", "verify-source"])
    action = p.parse_args().action
    if action == "prepare":
        case_materials()
    elif action == "pairs":
        dump(
            BASE / "pair_diagnosis.json",
            reversals(read_rows(BASE / "paper_results.jsonl.gz")),
        )
    else:
        verify_cases(action == "verify-source")
