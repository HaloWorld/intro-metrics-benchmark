"""Bound local inputs, reproducible serialization and Stage 2A-only writes."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import sys

from ..data import guarded

ROOT = Path(__file__).resolve().parents[3]
OLD = ROOT / "local/fulltext-ruler-stage1a"
OUT = ROOT / "local/fulltext-ruler-stage2a"
REG = OLD / "public/arxiv-registry"
ROSTER_SHA = "b4f1c59a0945461ca67d5a7061dd7436878435f2ca2c148bf165c0d9ba5c5e70"
OLD_CARDS_SHA = "8c2b9b60f3f6b001b4c97dcb0fb0499361a13d12ff10f4256922f912fb103d0b"
DATES = {"ICLR-2023": "2022-09-29T11:59:00Z", "ICLR-2025": "2024-10-02T11:59:00Z"}
SEED = "stage2a-direct-priors-v1"
MODEL = "gpt-6.2-sol"


def deps():
    for path in (ROOT / "local/reliability-audit-v1/deps", ROOT / "local/history-expand/h5lib"):
        if str(path) not in sys.path:
            sys.path.append(str(path))
    names = (
        "pyarrow",
        "rapidfuzz",
        "bs4",
        "soupsieve",
        "typing_extensions",
        "certifi",
        "requests",
        "urllib3",
        "idna",
        "charset_normalizer",
        "regex",
        "pymupdf",
    )
    cache = Path.home() / ".cache/uv/archive-v0"
    for name in names:
        if importlib.util.find_spec(name):
            continue
        for p in sorted(list(cache.glob("*/" + name)) + list(cache.glob("*/" + name + ".py"))):
            files = list(p.glob("*.cpython-*.so"))
            if not files or any(sys.implementation.cache_tag in f.name for f in files):
                sys.path.append(str(p.parent))
                break


def digest_bytes(b):
    return hashlib.sha256(b).hexdigest()


def digest(path):
    with guarded(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def read(path):
    return json.loads(guarded(path).read_bytes())


def output(name):
    path = guarded(OUT / name)
    if not path.is_relative_to(OUT) or ".." in Path(name).parts:
        raise ValueError("unregistered Stage 2A output path")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def save_bytes(name, data):
    p = output(name)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(data)
        tmp = Path(f.name)
    os.replace(tmp, p)
    return p


def save(name, obj):
    return save_bytes(
        name, (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    )


def papers():
    path = OLD / "cohorts.lock.json"
    if digest(path) != ROSTER_SHA or digest(OLD / "cards.json") != OLD_CARDS_SHA:
        raise ValueError("Stage 1A lock changed")
    rows = read(path)["papers"]
    if len({p["blind_id"] for p in rows}) != 117 or any(
        DATES[p["edition"]] != p["deadline"] for p in rows
    ):
        raise ValueError("unexpected cohort or cutoff")
    return rows


def ordered(keys, tag):
    return sorted(keys, key=lambda k: digest_bytes((SEED + "|" + tag + "|" + k).encode()))


def tokenizer():
    deps()
    loc = ROOT / "local/reliability-audit-v1/tokenizer"
    path = loc / "fb374d419588a4632f3f557e76b4b70aebbca790"
    if digest(path) != "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d":
        raise ValueError("offline o200k_base dictionary mismatch")
    os.environ["TIKTOKEN_CACHE_DIR"] = str(loc)
    import tiktoken

    return tiktoken.get_encoding("o200k_base")
