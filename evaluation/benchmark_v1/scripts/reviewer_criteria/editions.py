"""Build independent input packets, paper rosters, and evaluator-only tables."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import re
import struct
import sys
from urllib.parse import parse_qs, urlsplit
import zipfile
import zlib
from files import (
    DATA,
    LOCAL,
    OLD,
    ROOT,
    blind_id,
    blind_text,
    checked,
    digest,
    dump,
    file_hash,
    jsonl,
    order,
    read_rows,
    write_bytes,
)
from fetch import RE2, SOURCES

sys.path.insert(0, str(ROOT / "scripts/peer_tier"))
from originals import RemoteFile

NEURIPS_PROGRAM = (
    "https://neurips.cc/static/virtual/data/neurips-2026-orals-posters.json"
)
RE2_SIZE = 12423730643
GRADES = {"Poster": 0, "Spotlight": 1, "Oral": 2}


def publish(edition, roster, inputs, labels, human, meta):
    folder = DATA / edition.replace(" ", "-").lower()
    files = {
        "roster.jsonl.gz": roster,
        "inputs.jsonl.gz": inputs,
        "outcomes.jsonl.gz": labels,
        "early_scores.jsonl.gz": human,
    }
    for name, rows in files.items():
        jsonl(folder / name, rows)
    dump(
        folder / "manifest.json",
        dict(
            edition=edition,
            **meta,
            counts={k: len(v) for k, v in files.items()},
            sha256={k: file_hash(folder / k) for k in files},
        ),
    )
    print(
        edition,
        len(roster),
        "registered,",
        len(inputs),
        "anonymous inputs,",
        len(labels),
        "labels,",
        len(human),
        "early score rows",
        flush=True,
    )


def roster_row(edition, key):
    return dict(
        id=key,
        work_id="openreview:" + key,
        blind_id=blind_id(edition, key),
        forum="https://openreview.net/forum?id=" + key,
        doc_id=None,
        version_sha256=None,
        content_sha256=None,
        source_form=None,
        locator=None,
        status="source unavailable",
    )


def attach(row, text, version, source_form, locator, inputs):
    value = digest(text.encode())
    row.update(
        doc_id=row["work_id"] + "@" + version,
        version_sha256=version,
        content_sha256=value,
        source_form=source_form,
        locator=locator,
        status="ready",
    )
    inputs.append(
        dict(blind_id=row["blind_id"], content_sha256=value, introduction=text)
    )


def target(key, label, rank, source, status="included"):
    return dict(id=key, label=label, rank=rank, source=source, status=status)


def early(key, ratings, source, scale):
    return dict(
        id=key,
        ratings=ratings,
        scale=scale,
        source=source,
        timing="predecision_snapshot" if scale == "ICLR 2026" else "before_rebuttal",
        status="observed" if ratings else "missing",
    )


def iclr26():
    edition = "ICLR 2026"
    root = ROOT / "local/peer-tier-benchmark/margin/intro"
    registry = {
        r["id"]: r for r in read_rows(OLD / "papers.jsonl") if r["edition"] == edition
    }
    src = json.loads((OLD / "margin_main_sources.json").read_bytes())
    ins = []
    roster = []
    labels = []
    hs = []
    for r in src["attempts"]:
        k = r["id"]
        p = registry[k]
        row = roster_row(edition, k)
        row["status"] = r["status"]
        roster.append(row)
        labels.append(target(k, p["label"], p["grade"], p["event"], p["status"]))
        hs.append(
            early(
                k,
                p["early"],
                "reports/peer_tier_benchmark/early_provenance.json",
                edition,
            )
        )
        if r["status"] == "ok":
            text = checked(root / (k + ".txt"), r["text_sha256"]).read_text()
            attach(
                row,
                text,
                r["sha256"],
                "archived_anonymous_pdf",
                dict(
                    archive=r["archive"],
                    member=r["member"],
                    start=r["start"],
                    end=r["end"],
                    source=r["evidence_route"],
                ),
                ins,
            )
    publish(
        edition,
        roster,
        ins,
        labels,
        hs,
        dict(
            source_commit="50ba653",
            original_input_lock="f379430",
            frame="margin_main all attempted",
            tiers=GRADES,
            tier_support=["Poster", "Oral"],
        ),
    )


def nips26():
    edition = "NeurIPS 2026"
    folder = LOCAL / "sources"
    src = checked(
        folder / "neurips26.json",
        "827ded26a45499df274e6e03c98744d72f8811a5988eb50dc94c02e53c1f4370",
    )
    snap = json.loads(src.read_bytes())
    second = checked(
        folder / "neurips26-crosscheck.json",
        "85c2e9b7f17544f79d2066e761f2d1b1d5302141544c677beba134f083b12f04",
    )
    cross = {
        r["id"]: r for r in json.loads(second.read_bytes()) if r["track"] == "main"
    }
    if snap["count"] != len(snap["results"]) or snap["next"]:
        raise ValueError("partial program")
    labels = {}
    occ = Counter()
    aud = Counter()
    main_source = "https://openreview.net/group?id=NeurIPS.cc/2026/Conference"
    for r in snap["results"]:
        if r["eventtype"] != "Poster" or r["sourceurl"] != main_source:
            continue
        url = urlsplit(r["paper_url"])
        ids = parse_qs(url.query).get("id", [])
        if url.hostname != "openreview.net" or len(ids) != 1:
            raise ValueError("unresolved forum")
        k = ids[0]
        grade = re.fullmatch(
            r"Accept \((poster|spotlight|oral)\)", r["decision"], re.I
        )[1].title()
        occ[k] += 1
        row = target(
            k, r["decision"], GRADES[grade], "https://neurips.cc" + r["virtualsite_url"]
        )
        row["crosscheck"] = "no archived match"
        if k in cross:
            row["crosscheck"] = (
                "same tier" if cross[k]["status"] == grade else "different tier"
            )
            if row["crosscheck"] == "different tier":
                row["status"] = "conflicting"
        if k in labels and labels[k] != row:
            raise ValueError("ambiguous duplicate in official program")
        labels[k] = row
    for v in labels.values():
        aud[v["crosscheck"]] += 1
    roster = [roster_row(edition, k) for k in sorted(labels)]
    official = sorted(labels.values(), key=lambda r: r["id"])
    publish(
        edition,
        roster,
        [],
        official,
        [],
        dict(
            tiers=GRADES,
            frame="2026-12-07 official main-track base events",
            program=NEURIPS_PROGRAM,
            program_sha256=file_hash(src),
            all_events=snap["count"],
            duplicates=sum(v - 1 for v in occ.values()),
            crosscheck=dict(aud),
            crosscheck_source="https://github.com/papercopilot/paperlists/blob/f4fa42d0eb48ca73c479ab08979eab43ec616ed9/nips/nips2026.json",
            label_counts=dict(Counter(v["label"] for v in official)),
            missing_inputs="Anonymous submitted version and before-rebuttal ratings have not been verified. Final scores and camera-ready files are ineligible.",
        ),
    )


def md_section(raw, key):
    s = raw.decode()
    lines = s.splitlines()
    title = next((l.lstrip("# ").strip() for l in lines if l.startswith("# ")), "")
    head = next(
        (
            i
            for i, l in enumerate(lines)
            if re.match(
                r"^#{1,3}\s+(?:\d{1,3}\s+)?(?:1\.?\s*)?I\s*NTRODUCTION(?:\s+AND\s+(?:MOTIVATION|BACKGROUND))?\s*$",
                l,
                re.I,
            )
        ),
        None,
    )
    if head is None:
        raise ValueError("unverified introduction heading")
    if not re.search(
        r"\banonymous (?:authors?|submission)", "\n".join(lines[:head]), re.I
    ):
        raise ValueError("anonymous original marker missing")
    end = next(
        (
            i
            for i in range(head + 1, len(lines))
            if re.match(r"^#{1,3}\s+(?:\d{1,3}\s+)?2\.?\s+[A-Z]", lines[i])
        ),
        None,
    )
    if end is None or any(
        re.match(r"^#{1,2}\s+(?:[3-9]\.?\s+|references\b)", l, re.I)
        for l in lines[head + 1 : end]
    ):
        raise ValueError("unverified second-section boundary")
    # Re² sometimes retains the printed line-number column in the Markdown.
    body = [re.sub(r"^\s*\d{1,3}\s{2,}", "", l) for l in lines[head + 1 : end]]
    return blind_text(body, title, key), dict(
        start=[head + 1, lines[head]], end=[end + 1, lines[end]]
    )


def member_bytes(rec):
    name, offset, compressed, size, method, crc = rec
    cache = LOCAL / "nips21-members" / (name.split("/")[-3] + ".md")
    if cache.is_file():
        raw = cache.read_bytes()
    else:
        reader = RemoteFile(RE2 + "papers.zip", RE2_SIZE)
        reader.seek(offset)
        header = reader.read(30 + len(name.encode()) + 65535 + compressed)
        if header[:4] != b"PK\x03\x04" or method != 8:
            raise ValueError("unexpected ZIP header")
        namelen, extra = struct.unpack_from("<HH", header, 26)
        if header[30 : 30 + namelen].decode() != name:
            raise ValueError("unexpected ZIP member")
        start = 30 + namelen + extra
        raw = zlib.decompress(header[start : start + compressed], -15)
    if len(raw) != size or zlib.crc32(raw) & 0xFFFFFFFF != crc:
        raise ValueError("ZIP CRC or size mismatch")
    if not cache.is_file():
        write_bytes(cache, raw)
    return raw


def nips21():
    import pyarrow.parquet as pq
    import pyarrow.compute as pc

    edition = "NeurIPS 2021"
    folder = LOCAL / "sources"
    hist = ROOT / "local/historical400/work/re2-zipentries.json"
    if hist.is_file():
        index = json.loads(hist.read_bytes())
    else:
        with zipfile.ZipFile(RemoteFile(RE2 + "papers.zip", RE2_SIZE)) as z:
            index = [
                [
                    x.filename,
                    x.header_offset,
                    x.compress_size,
                    x.file_size,
                    x.compress_type,
                    x.CRC,
                ]
                for x in z.infolist()
            ]
    prefix = "papers/NeurIPS/NeurIPS 2021/NeurIPS 2021 Conference/"
    members = {
        r[0].split("/")[-3]: r
        for r in index
        if r[0].startswith(prefix)
        and r[0].endswith("/Initial_manuscript_md/Initial_manuscript.md")
    }
    records = {}
    frames = Counter()
    for fp in ("re2-test.parquet", "re2-train.parquet"):
        source_url, _, expected = SOURCES[fp]
        f = pq.ParquetFile(checked(folder / fp, expected))
        for batch in f.iter_batches(
            columns=[
                "paper_id",
                "decision",
                "conference_year_track",
                "reviews.list.element.initial_score.rating",
                "reviews.list.element.reviewer_id",
            ]
        ):
            for r in batch.filter(
                pc.equal(
                    batch.column("conference_year_track"), "NeurIPS 2021 Conference"
                )
            ).to_pylist():
                m = re.fullmatch(r"Accept \((Poster|Spotlight|Oral)\)", r["decision"])
                k = r["paper_id"]
                if not m:
                    continue
                if k in records:
                    raise ValueError("duplicate forum across review shards")
                rated = {}
                for v in r["reviews"]:
                    reviewer = v["reviewer_id"]
                    value = v["initial_score"]["rating"]
                    if value in (None, "null", ""):
                        continue
                    x = re.fullmatch(r"(10|[1-9])\s*:.*", value, re.S)
                    if not x:
                        raise ValueError("unknown native early score")
                    score = int(x[1])
                    if reviewer in rated and rated[reviewer] != score:
                        raise ValueError(
                            "conflicting nonmissing scores for one reviewer"
                        )
                    rated[reviewer] = score
                scores = list(rated.values())
                records[k] = (m[1], r["decision"], scores, source_url)
                frames[m[1]] += 1
    selected = [
        k
        for g in GRADES
        for k in sorted(
            (i for i, r in records.items() if r[0] == g),
            key=lambda i: order(edition, i),
        )[:40]
    ]

    def prepare(k):
        row = roster_row(edition, k)
        ins = []
        if k in members:
            try:
                raw = member_bytes(members[k])
                text, loc = md_section(raw, k)
                attach(
                    row,
                    text,
                    digest(raw),
                    "deadline_markdown",
                    dict(archive=RE2 + "papers.zip", member=members[k][0], **loc),
                    ins,
                )
            except (ValueError, OSError) as exc:
                row["status"] = str(exc)[:130]
        return row, ins

    with ThreadPoolExecutor(max_workers=5) as pool:
        prepared = list(pool.map(prepare, selected))
    roster = [r for r, ins in prepared]
    ins = [x for r, ix in prepared for x in ix]
    labels = [
        target(k, records[k][1], GRADES[records[k][0]], records[k][3]) for k in selected
    ]
    hs = [early(k, records[k][2], records[k][3], edition) for k in selected]
    publish(
        edition,
        roster,
        ins,
        labels,
        hs,
        dict(
            tiers=GRADES,
            frame="Re² public main-track accepted papers",
            frame_counts=dict(frames),
            registered_per_tier=40,
            archive_commit="0171bacee24a9d405792a32231dabcdb3788b365",
            source_status=dict(Counter(r["status"] for r in roster)),
            native_scale=[1, 10],
            review_cutoff="initial_score.rating only",
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cohort", choices=["iclr26", "nips26", "nips21"])
    args = p.parse_args()
    {"iclr26": iclr26, "nips26": nips26, "nips21": nips21}[args.cohort]()
