"""Read only named development artifacts. Never discover inputs by walking local/."""
import gzip
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / "local"
HIST = LOCAL / "history-text-v2/release"
MAIN = LOCAL / "v3-maintext"
SOL = LOCAL / "sol-v2-study-release"
OUT = LOCAL / "fulltext-ruler-stage0"
FORBIDDEN = (LOCAL / "test600-work", LOCAL / "benchmark-pdfs")


def guarded(path):
    """Refuse the sealed tree, aliases and untrusted symlinks before opening files."""
    path = Path(os.path.abspath(path))
    if any(path.is_relative_to(p) for p in FORBIDDEN):
        raise ValueError("sealed input")
    if path.is_relative_to(ROOT):
        current = ROOT
        for part in path.relative_to(ROOT).parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("symlink outside the registered file chain")
    return path


def defend_offline():
    def audit(event, args):
        if event.startswith("socket.") and event in {
            "socket.connect", "socket.sendto", "socket.getaddrinfo", "socket.gethostbyname"
        }:
            raise RuntimeError("Stage 0 is offline")
        if event in {"open", "os.listdir", "os.scandir"} and args and isinstance(args[0], (str, bytes)):
            p = Path(os.path.abspath(os.fsdecode(args[0])))
            if any(p.is_relative_to(q) for q in FORBIDDEN):
                raise RuntimeError("sealed input")
    sys.addaudithook(audit)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with guarded(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    with guarded(path).open("rb") as stream:
        return json.load(stream)


def rows(path):
    with gzip.open(guarded(path), "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def index(records, key="blind_id"):
    keyed = {r[key]: r for r in records}
    if len(keyed) != len(records):
        raise ValueError(f"duplicate {key}")
    return keyed


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bound_file(base, relative, expected):
    rel = Path(relative)
    require(not rel.is_absolute() and ".." not in rel.parts, "unregistered path")
    p = guarded(base / rel)
    require(digest(p) == expected, f"source fingerprint mismatch: {relative}")
    return p


DEADLINES = {
    "ICLR-2022": ("2021-10-06T00:00:00Z", "Oct 6 00:00 UTC", "https://iclr.cc/Conferences/2022/Dates"),
    "NeurIPS-2022": ("2022-05-19T20:00:00Z", "May 19 20:00 UTC", "https://neurips.cc/Conferences/2022/Dates"),
    "ICLR-2023": ("2022-09-29T11:59:00Z", "Sep 28 AoE", "https://iclr.cc/Conferences/2023/Dates"),
    "ICLR-2024": ("2023-09-29T11:59:00Z", "Sep 28 AoE", "https://iclr.cc/Conferences/2024/Dates"),
    "ICLR-2025": ("2024-10-02T11:59:00Z", "Oct 1 AoE", "https://iclr.cc/Conferences/2025/Dates"),
}


def load_inventory():
    manifest = read(HIST / "manifest.json")["files"]
    for name in ("inventory", "intros", "early-reviews", "screen", "confirmation", "discovery"):
        name += ".jsonl.gz"
        bound_file(HIST, name, manifest[name])
    papers = index(rows(HIST / "inventory.jsonl.gz"))
    require(len({p["family"] for p in papers.values()}) == len(papers), "duplicate family")
    for role in ("screen", "confirmation", "discovery"):
        sub = index(rows(HIST / (role + ".jsonl.gz")))
        require(set(sub) == {k for k, p in papers.items() if p["role"] == role}, "roster mismatch")
        for k, r in sub.items():
            require(all(papers[k].get(field) == v for field, v in r.items()), "metadata mismatch")
    intros = index(rows(HIST / "intros.jsonl.gz"))
    require(set(papers) == set(intros), "intro coverage changed")
    for k, p in papers.items():
        require(p["edition"] in DEADLINES and p["year"] == int(p["edition"][-4:]), "unknown edition")
        require(sha(intros[k]["introduction"].encode()) == p["introduction_sha256"], "changed intro")
        src = p["source"]
        if p["carrier"] == "native_pdf":
            require(p["has_native_pdf"] and src["original_proof"], "unbound PDF")
            bound_file(LOCAL / "history-expand", p["pdf_path"], p["pdf_sha256"])
        elif p["carrier"] == "initial_md_tex":
            for ext in ("md", "tex"):
                member = Path(src[ext]["member"])
                require(member.parts[-3:] == (p["id"], "Initial_manuscript_" + ext, "Initial_manuscript." + ext),
                        "wrong forum or edition of source")
                bound_file(LOCAL, src[ext]["cache_path"], src[ext]["sha256"])
        elif p["carrier"] == "transcript":
            require(src["member"] == p["id"] and src["pages"] > 1, "unbound transcript")
            bound_file(LOCAL, src["cache_path"], src["cache_sha256"])
        else:
            raise ValueError("unknown carrier")
    return papers


def cross_counts(records):
    cell = Counter((r["role"], r["edition"], r["tier"], r["type"]) for r in records)
    return [dict(pool=k[0], edition=k[1], tier=k[2], type=k[3], n=n)
            for k, n in sorted(cell.items())]
