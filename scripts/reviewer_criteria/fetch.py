"""Fetch one immutable artifact, checking byte ranges and the complete SHA-256."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from files import ROOT, LOCAL, checked

sys.path.insert(0, str(ROOT / "scripts/peer_tier"))
from originals import RemoteFile

RE2 = "https://huggingface.co/datasets/Daoze/ReviewRebuttal/resolve/0171bacee24a9d405792a32231dabcdb3788b365/"
WOOG = "https://huggingface.co/datasets/woog/open-text-detector-papers/resolve/b9bfffba0c81927866a747d48c6c259fb42edd76/"
SOURCES = {
    "iclr26-early-reviews.parquet": (
        "https://huggingface.co/datasets/davidheineman/iclr-2026/resolve/"
        "4722a68aee23c0cf5b3543760bbea5cee4b09ffa/data/main-00000-of-00001.parquet",
        125599528,
        "9b20abb220dc9275cc2257e2ac6c8c35b7f6b10a494487df30a1027471e9bc2f",
    ),
    "iclr27-direct.parquet": (
        WOOG + "direct/iclr-2027.parquet",
        1649758725,
        "107e3d9c701e000b191297380db8ffd2672dafa00835d6b36878cee29a667a05",
    ),
    "iclr27.parquet": (
        WOOG + "clean/iclr-2027.parquet",
        1492695999,
        "badbcdf5340c3a48786cc44ab0fad9087b1fbfcca0ad27ffff99dbd305f94371",
    ),
    "re2-train.parquet": (
        RE2 + "reviews_parquet/train/train.parquet",
        110743742,
        "9395fa18830d83fb42af38f10d4dc0307809c0c64da56df6f505f92415b35b42",
    ),
    "re2-test.parquet": (
        RE2 + "reviews_parquet/test/test.parquet",
        6539222,
        "c4868541e71ffcea83745f5dd36d0b7d581c24f2f9873fa4f4a7165a216a4037",
    ),
}


def fetch(name, prefix=None):
    url, size, expected = SOURCES[name]
    target = LOCAL / "sources" / name
    if target.exists():
        checked(target, expected)
        return
    tmp = target.with_suffix(".chunks")
    tmp.mkdir(parents=True, exist_ok=True)
    width = 4 * 1024**2

    def block(i):
        end = min(size, i + width)
        dest = tmp / str(i)
        if dest.is_file() and dest.stat().st_size == end - i:
            return dest
        if prefix and prefix.stat().st_size >= end:
            with prefix.open("rb") as f:
                f.seek(i)
                raw = f.read(end - i)
        else:
            raw = RemoteFile(url, size).block(i, end)
        partial = dest.with_suffix(".part")
        partial.write_bytes(raw)
        partial.replace(dest)
        return dest

    ranges = range(0, size, width)
    with ThreadPoolExecutor(max_workers=8) as pool:
        for n, _ in enumerate(pool.map(block, ranges), 1):
            if n % 50 == 0:
                print(f"{name}: {n}/{len(ranges)} ranges", flush=True)
    joined = target.with_suffix(".joining")
    with joined.open("wb") as out:
        for i in ranges:
            out.write((tmp / str(i)).read_bytes())
    checked(joined, expected).replace(target)
    for i in ranges:
        (tmp / str(i)).unlink()
    tmp.rmdir()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=SOURCES)
    p.add_argument("--partial-prefix", type=Path)
    args = p.parse_args()
    fetch(args.name, args.partial_prefix)
