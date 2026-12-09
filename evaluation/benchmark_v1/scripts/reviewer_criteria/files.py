"""Deterministic, offline-friendly files for the cross-edition benchmark."""

import gzip
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/peer_editions"
REPORT = ROOT / "reports/reviewer_criteria"
LOCAL = ROOT / "local/reviewer-criteria"
OLD = ROOT / "reports/peer_tier_benchmark"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checked(path, expected):
    if file_hash(path) != expected:
        raise ValueError(f"Unexpected source fingerprint: {path}")
    return path


def write_bytes(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(raw)
    Path(tmp.name).replace(path)


def dump(path, data):
    write_bytes(
        path,
        (
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode(),
    )


def jsonl(path, rows):
    raw = "".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        + "\n"
        for row in rows
    ).encode()
    write_bytes(
        path,
        gzip.compress(raw, compresslevel=9, mtime=0) if path.suffix == ".gz" else raw,
    )


def read_rows(path):
    with (
        gzip.open(path, "rt", encoding="utf8")
        if path.suffix == ".gz"
        else path.open(encoding="utf8")
    ) as src:
        return [json.loads(line) for line in src]


def order(edition, paper_id):
    return digest(("review-intro-v1|" + edition + "|" + paper_id).encode())


def blind_id(edition, paper_id):
    return digest(("anonymous-packet-v1|" + edition + "|" + paper_id).encode())[:24]


def norm(s):
    return "".join(
        c for c in unicodedata.normalize("NFKC", s).casefold() if c.isalnum()
    )


def blind_text(lines, title, key):
    text = "\n".join(
        line.strip()
        for line in lines
        if line.strip() and not re.fullmatch(r"\d{1,4}", line.strip())
    )
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "[figure]", text)
    text = re.sub(r"https?://\S+|www\.\S+", "[link removed]", text, flags=re.I)
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[email removed]", text)
    if title and len(norm(title)) >= 8 and norm(title) in norm(text):
        pattern = r"\W*".join(
            re.escape(ch) for ch in unicodedata.normalize("NFKC", title) if ch.isalnum()
        )
        text = re.sub(pattern, "[paper title removed]", text, flags=re.I)
        if norm(title) in norm(text):
            raise ValueError("title masking could not be verified")
    if key in text or re.search(
        r"\b(?:ICLR|NeurIPS|NIPS)\s*(?:20(?:21|26|27))\b|\b(?:accepted (?:as|at|to)|anonymous authors?|paper under.{0,18}review|published as a conference paper|oral presentation at|spotlight (?:at|paper at))\b",
        text,
        re.I,
    ):
        raise ValueError("identity or decision marker")
    if not 120 <= len(text.split()) <= 3500:
        raise ValueError("section length outside range")
    if re.search(
        r"\b(?:ignore (?:all |any )?(?:previous|prior) instructions|system prompt|as an ai (?:model|assistant))\b",
        text,
        re.I,
    ):
        raise ValueError("instruction-like text in manuscript")
    return text
