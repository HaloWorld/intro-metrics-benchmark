"""Draw a disjoint 2023 development sample and verify the original submission members."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
import struct
import sys
import zlib

from files import (
    DATA,
    LOCAL,
    REPORT,
    ROOT,
    blind_text,
    checked,
    digest,
    dump,
    jsonl,
    norm,
    read_rows,
    write_bytes,
)

sys.path.insert(0, str(ROOT / "scripts/peer_tier"))
from originals import RemoteFile

sys.path.insert(0, str(ROOT))
from pipeline.route_markdown import checked_intro_lines, markdown_blocks

OUT = REPORT / "historical_pilot2"
OLD = REPORT / "historical_pilot"
REV = "0171bacee24a9d405792a32231dabcdb3788b365"
ARCHIVE = (
    f"https://huggingface.co/datasets/Daoze/ReviewRebuttal/resolve/{REV}/papers.zip"
)
SIZE = 12423730643
PREFIX = "papers/ICLR/ICLR 2023/ICLR 2023 Conference/"
TAIL = "/Initial_manuscript_md/Initial_manuscript.md"
TIERS = ("Accept: poster", "Accept: notable-top-25%", "Accept: notable-top-5%")
SALT = "review-criteria-five-level-diagnostic-v2|"
HASHES = {
    "train": "9395fa18830d83fb42af38f10d4dc0307809c0c64da56df6f505f92415b35b42",
    "test": "c4868541e71ffcea83745f5dd36d0b7d581c24f2f9873fa4f4a7165a216a4037",
}
START = re.compile(
    r"^#{1,3}\s+(?:[0-9]{1,3}\s+)?(?:1[.)]?\s+|I\.\s+)?introductio[nN]\s*$", re.I
)
END = re.compile(r"^#{1,3}\s+(?:[0-9]{2,3}\s+)?(?:2[.)]?|II\.?)\s+\S", re.I)


def frame():
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    hist = ROOT / "local/historical400"
    excluded = {r["forum_id"] for r in read_rows(hist / "results/papers.jsonl")}
    excluded.update(r["id"] for r in read_rows(OLD / "inputs.jsonl.gz"))
    excluded.update(r["id"] for r in read_rows(DATA / "historical/reviews.jsonl.gz"))
    excluded.update(
        r["forum_id"] for r in read_rows(DATA / "historical/anchored_cases.jsonl.gz")
    )
    directory = json.loads((hist / "work/re2-zipentries.json").read_bytes())
    members = {
        r[0][len(PREFIX) : -len(TAIL)]: r
        for r in directory
        if r[0].startswith(PREFIX) and r[0].endswith(TAIL)
    }
    candidates = {}
    for part, sha in HASHES.items():
        path = checked(LOCAL / "sources" / f"re2-{part}.parquet", sha)
        for batch in pq.ParquetFile(path).iter_batches(
            columns=["paper_id", "conference_year_track", "decision"]
        ):
            for r in batch.filter(
                pc.equal(batch.column(1), "ICLR 2023 Conference")
            ).to_pylist():
                k, tier = r["paper_id"], r["decision"]
                if k not in excluded and k in members and tier in TIERS:
                    if k in candidates:
                        raise ValueError("duplicate historical decision")
                    candidates[k] = dict(id=k, stratum=tier, member=members[k])
    rows = sorted(candidates.values(), key=lambda r: digest((SALT + r["id"]).encode()))
    jsonl(OUT / "frame.jsonl.gz", rows)
    print("registered historical source frame", len(rows))


def manuscript(row):
    name, offset, compressed, size, method, crc = row["member"]
    if name != PREFIX + row["id"] + TAIL or method != 8:
        raise ValueError("unexpected historical archive entry")
    path = LOCAL / "historical-pilot2-sources" / (row["id"] + ".md")
    if path.is_file():
        raw = path.read_bytes()
    else:
        remote = RemoteFile(ARCHIVE, SIZE)
        remote.seek(offset)
        block = remote.read(30 + len(name.encode()) + 65535 + compressed)
        sig, *_, name_len, extra_len = struct.unpack("<4s5H3I2H", block[:30])
        if sig != b"PK\x03\x04" or block[30 : 30 + name_len].decode() != name:
            raise ValueError("archive header mismatch")
        start = 30 + name_len + extra_len
        raw = zlib.decompress(block[start : start + compressed], -15)
    if len(raw) != size or zlib.crc32(raw) != crc:
        raise ValueError("archive content mismatch")
    if not path.exists():
        write_bytes(path, raw)
    return raw


def section(raw, row, titles):
    lines = raw.decode().splitlines()
    starts = [i for i, s in enumerate(lines) if START.fullmatch(s.strip())]
    if len(starts) != 1:
        raise ValueError("no unique introduction heading")
    a = starts[0]
    title = next((s[2:].strip() for s in lines[:a] if s.startswith("# ")), "")
    if not title or not re.search(
        r"\banonymous authors?\b|under double.blind review", "\n".join(lines[:a]), re.I
    ):
        raise ValueError("no title or anonymous submission marker")
    if norm(title) in titles:
        raise ValueError("reserved historical title")
    b = next((i for i in range(a + 1, len(lines)) if END.match(lines[i].strip())), None)
    if b is None:
        raise ValueError("no explicit next numbered section")
    section_lines, clipped = checked_intro_lines(lines[a:b])
    if clipped:
        raise ValueError("ambiguous section boundary")
    if any(
        re.match(r"^#{1,2}\s+(?!1\.\d|(?:fig(?:ure)?|table)\b)\D", s, re.I)
        for s in section_lines[1:]
    ):
        raise ValueError("ambiguous unnumbered peer section")
    # Keep the manuscript's wording and figures' textual descriptions. Drop layout-only blocks.
    prose = [
        s
        for _, _, s in markdown_blocks(section_lines[1:])
        if not re.match(r"^!\[|^<table\b|^---$|^\|", s, re.I)
    ]
    body = blind_text(prose, title, row["id"])
    if re.search(
        r"\b(?:ICLR|NeurIPS)\s*2023\b|\b(?:poster|oral|spotlight) (?:at|presentation)|openreview\.net",
        body,
        re.I,
    ):
        raise ValueError("identity or presentation marker")
    return dict(
        id=row["id"],
        blind_id=digest(("pilot2-blind|" + row["id"]).encode())[:24],
        member=row["member"][0],
        source_sha256=digest(raw),
        source_lines=[a + 1, b + 1],
        source_headings=[lines[a], lines[b]],
        body_sha256=digest(body.encode()),
        body=body,
    )


def draw_from_frame(rows, out, per_stratum, salt, blind_prefix=None):
    # Only title metadata for old 2023 benchmark exclusions. No manuscript, score or review.
    titles = {
        norm(r["title"])
        for part in ("dev", "test")
        for r in read_rows(ROOT / "data/benchmark" / (part + ".jsonl"))
        if r["year"] == 2023
    }

    def draw_stratum(tier):
        chosen, attempts = [], []
        for row in rows:
            if row["stratum"] != tier:
                continue
            raw = manuscript(
                row
            )  # Network/CRC failures stop the draw, never silently skip.
            try:
                paper = section(raw, row, titles)
            except ValueError as exc:
                attempts.append([row["id"], str(exc)])
                continue
            attempts.append([row["id"], "included"])
            if blind_prefix:
                paper["blind_id"] = digest((blind_prefix + row["id"]).encode())[:24]
            chosen.append(paper)
            if len(chosen) == per_stratum:
                return chosen, attempts
        raise ValueError("insufficient qualified historical material")

    with ThreadPoolExecutor(max_workers=3) as pool:
        strata = list(pool.map(draw_stratum, TIERS))
    chosen = sorted(
        [r for papers, _ in strata for r in papers],
        key=lambda r: digest((salt + r["id"]).encode()),
    )
    if len({r["body_sha256"] for r in chosen}) != per_stratum * len(TIERS):
        raise ValueError("duplicate manuscript text")
    jsonl(out / "inputs.jsonl.gz", chosen)
    dump(
        out / "selection.json",
        dict(
            source=ARCHIVE,
            archive_bytes=SIZE,
            selection_salt=salt,
            strata={tier: attempts for tier, (_, attempts) in zip(TIERS, strata)},
        ),
    )
    print("prepared", len(chosen), "new historical introductions", flush=True)


def draw():
    draw_from_frame(read_rows(OUT / "frame.jsonl.gz"), OUT, 10, SALT)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["frame", "draw"])
    {"frame": frame, "draw": draw}[ap.parse_args().action]()
