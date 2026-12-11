"""Recover individual overall ratings at exactly the registered pre-response revisions."""
import io
import json
import pickle
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

import h5py
import numpy as np
import pyarrow.parquet as pq

from .data import HIST, LOCAL, SOL, bound_file, index, read, require, rows, sha

# Source pins from the historical human-source receipts; apply the same join to
# discovery and reserve, whose released early-review rows only contain prose.
ARCHIVES = {
    "ICLR-2022": "history-text-v2/raw/jer22-notes.parquet",
    "NeurIPS-2022": "history-text-v2/raw/neurips22-notes.h5",
    "ICLR-2023": "history-expand/fed23-complete.h5",
    "ICLR-2024": "golden-v2-sources/iclr2024-nov11-reviews.jsonl",
    "ICLR-2025": "golden-v2-sources/jer25-official-note-fields.parquet",
}
CLOSE = {
    "ICLR-2022": "2021-11-09T07:59:00", "NeurIPS-2022": "2022-07-26T16:00:00",
    "ICLR-2023": "2022-11-04T00:00:00", "ICLR-2024": "2023-11-11T00:00:00",
    "ICLR-2025": "2024-11-13T00:00:00",
}


class ArrayReader(pickle.Unpickler):
    """The pinned legacy HDF5 stores arrays of OpenReview dictionaries as objects."""
    def find_class(self, module, name):
        if module in ("numpy.core.multiarray", "numpy._core.multiarray") and name in ("_reconstruct", "scalar"):
            return getattr(np._core.multiarray, name)
        if module in ("numpy.core.numeric", "numpy._core.numeric") and name == "_frombuffer":
            return np._core.numeric._frombuffer
        if module == "numpy" and name in ("ndarray", "dtype"):
            return getattr(np, name)
        raise ValueError("unexpected class in pinned HDF archive")


def selected_notes(path, target):
    if path.suffix == ".h5":
        cols = {}
        with h5py.File(path, "r") as file:
            g = file["df"]
            for name in g:
                if not name.endswith("_items"):
                    continue
                items = g[name]
                decoded = ArrayReader(io.BytesIO(items[0].tobytes())).load() if items.dtype.kind == "O" else items[()]
                fields = [x.decode() if isinstance(x, bytes) else x for x in decoded.tolist()]
                wanted = [(i, f) for i, f in enumerate(fields) if f == "id" or str(f).isdigit()]
                if wanted:
                    ds = g[name[:-5] + "values"]
                    arr = ArrayReader(io.BytesIO(ds[0].tobytes())).load() if ds.dtype.kind == "O" else ds[()]
                    cols.update({f: arr[:, i] for i, f in wanted})
        ids = cols.pop("id")
        for i, forum in enumerate(ids):
            if forum in target:
                for column in cols.values():
                    n = column[i]
                    if isinstance(n, dict) and n.get("forum") == forum:
                        yield n
    elif path.suffix == ".parquet":
        for batch in pq.ParquetFile(path).iter_batches(batch_size=192, columns=["paper_id", "api_raw_review"]):
            for row in batch.to_pylist():
                if row["paper_id"] in target:
                    raw = row["api_raw_review"]
                    n = json.loads(raw) if isinstance(raw, str) else raw
                    if n and n.get("forum") == row["paper_id"]:
                        yield n
    else:
        with path.open() as stream:
            for line in stream:
                for n in json.loads(line)["notes"]:
                    if n.get("forum") in target:
                        yield n


def value(obj):
    return obj.get("value") if isinstance(obj, dict) else obj


def rating(content):
    grades = set()
    for field in ("rating", "recommendation", "overall_rating", "overall_recommendation", "overall"):
        v = value(content.get(field))
        if v is None:
            continue
        m = re.fullmatch(r"\s*(10|[1-9])(?:\.0+)?(?:\s*[:：\-–].*)?\s*", str(v), re.S)
        if not m:
            return None
        grades.add(int(m[1]))
    return grades.pop() if len(grades) == 1 else None


def exact_note(n, ref, edition):
    forum = ref["forum"]
    if n.get("id") != ref["id"] or n.get("forum") != forum or n.get("replyto") != forum:
        return None
    signatures = tuple(sorted(s for s in n.get("signatures", []) if "reviewer" in s.lower()))
    prefix = edition.replace("-", ".cc/") + "/Conference/"
    inv = n.get("invitations") or [n.get("invitation", "")]
    if len(signatures) != 1 or not any(x.startswith(prefix) and x.endswith("/Official_Review") for x in inv):
        return None
    if ref.get("reviewer") and set(ref["reviewer"]) != set(signatures):
        return None
    content = n["content"]
    fields = {
        "ICLR-2022": ["main_review"], "NeurIPS-2022": ["strengths_and_weaknesses"],
        "ICLR-2023": ["strength_and_weaknesses"],
    }.get(edition, ["strengths", "weaknesses"])
    prose = "\n".join(str(value(content[k])) for k in fields if value(content.get(k))).strip()
    modified = n.get("mdate") if edition == "ICLR-2025" else n.get("tmdate") or n.get("mdate")
    if modified != ref["modified_ms"] or sha(prose.encode()) != ref["text_sha256"]:
        return None
    close = datetime.fromisoformat(CLOSE[edition]).replace(tzinfo=timezone.utc).timestamp() * 1000
    if modified >= close or ref.get("first_author_reply_ms") and modified >= ref["first_author_reply_ms"]:
        return None
    return signatures[0], rating(content)


def source_precedes_rating(paper, created_ms):
    # Native originals and explicitly named Initial_manuscript members are
    # registered submission versions. A transcript only has a dated PDF witness.
    if paper["carrier"] != "transcript":
        return True
    witness = datetime.fromisoformat(paper["source"]["last_blind_modification"])
    return created_ms is not None and witness.timestamp() * 1000 < created_ms


def recover(papers):
    pins = read(SOL / "confirmation-human-sources.json")
    refs = defaultdict(dict)
    for ref in rows(HIST / "early-reviews.jsonl.gz"):
        p = papers[ref["blind_id"]]
        ed = p["edition"]
        require(ref["forum"] == p["id"] and ref["edition"] == ed and ref["id"] in p["review_ids"]
                and ref["source"] == pins[ed]["registered_archive"]
                and sha(ref["text"].encode()) == ref["text_sha256"], "early-review binding")
        require(ref["id"] not in refs[ed], "duplicate registered note")
        refs[ed][ref["id"]] = ref
    verified = {}
    flags = Counter()
    for ed, wanted in refs.items():
        source = bound_file(LOCAL, ARCHIVES[ed], pins[ed]["local_sha256"])
        matches = defaultdict(set)
        for raw in selected_notes(source, {r["forum"] for r in wanted.values()}):
            note = raw.get("id")
            if note in wanted:
                v = exact_note(raw, wanted[note], ed)
                if v is not None:
                    dates = [date for date in (raw.get("tcdate"), raw.get("cdate"), wanted[note].get("created_ms"))
                             if isinstance(date, int) and date > 0]
                    matches[note].add((*v, min(dates) if dates else None))
        for note, vs in matches.items():
            if len(vs) == 1:
                reviewer, grade, created_ms = next(iter(vs))
                if grade is not None:
                    verified[ed, note] = (reviewer, grade, created_ms)
    # The two independent sets of historical per-note numeric receipts must agree.
    for role in ("screen", "confirmation"):
        snapshot = index(rows(SOL / (role + "-human.jsonl.gz")), "note_id")
        expected = {n for p in papers.values() if p["role"] == role for n in p["review_ids"]}
        require(set(snapshot) == expected, "numeric receipt coverage")
        for n, row in snapshot.items():
            ed = row["edition"]
            ref = refs[ed][n]
            require(row["blind_id"] == ref["blind_id"] and row["modified_ms"] == ref["modified_ms"]
                    and row["source"] == ref["source"] and row["text_sha256"] == ref["text_sha256"]
                    and row["rating"] == verified.get((ed, n), (None, None))[1], "numeric receipt mismatch")
    for p in papers.values():
        notes = p["review_ids"]
        require(len(set(notes)) == p["review_count"] == len(notes), "duplicate or missing registration")
        records = []
        reviewers = set()
        for note in notes:
            if (p["edition"], note) not in verified:
                continue
            reviewer, grade, created = verified[p["edition"], note]
            require(reviewer not in reviewers, "same reviewer has multiple votes on one paper")
            reviewers.add(reviewer)
            ref = refs[p["edition"]][note]
            records.append({"note_key": sha((p["blind_id"] + note).encode())[:20],
                            "score": grade, "created_ms": created, "revision_ms": ref["modified_ms"],
                            "source_version_bound": source_precedes_rating(p, created)})
        p["rating_records"] = records
        p["ratings"] = [r["score"] for r in records]
        p["source_bound_ratings"] = [r["score"] for r in records if r["source_version_bound"]]
        p["complete"] = len(records) == len(notes)
        flags["registered_notes"] += len(notes)
        flags["matched_notes"] += len(records)
        flags["source_bound_notes"] += len(p["source_bound_ratings"])
    return dict(flags)
