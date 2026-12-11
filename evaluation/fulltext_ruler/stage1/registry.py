"""Public arXiv metadata for local identity resolution. No per-target query leaves the machine."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import time
import tempfile
from .common import OUT, read
from .public_data import fetch
from ..data import digest

DIR = OUT / "public/arxiv-registry"
REV = "c428226b689a0e17db2cd55265133b9eca15d97f"
BASE = "https://huggingface.co"


def metadata():
    fetch(
        f"{BASE}/api/datasets/librarian-bots/arxiv-metadata-snapshot/tree/{REV}/data?recursive=false&expand=false&limit=100",
        DIR / "files.json",
    )

    resume_ranges()


def resume_ranges():
    """Resume large public LFS objects in verified HTTP byte ranges."""
    listing = read(DIR / "files.json")
    pending = []
    for r in listing:
        if not r["path"].endswith(".parquet"):
            continue
        dst = DIR / Path(r["path"]).name
        if dst.exists() and dst.stat().st_size == r["size"] and digest(dst) == r["lfs"]["oid"]:
            continue
        pending.append((r, dst))

    def part(arg):
        r, dst, lo, hi = arg
        out = DIR / "ranges" / dst.stem / (str(lo) + ".part")
        if out.exists() and out.stat().st_size == hi - lo + 1:
            return out
        for attempt in range(3):
            # Separate URL per range avoids stale signed redirect caches.
            url = f"{BASE}/datasets/librarian-bots/arxiv-metadata-snapshot/resolve/{REV}/{r['path']}?download=true&range_start={lo}&attempt={attempt}"
            try:
                return fetch(url, out, byte_range=(lo, hi), timeout=180, maxsize=hi - lo + 2)
            except (OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(2 + attempt * 2)

    size = 8 * 1024 * 1024
    with ThreadPoolExecutor(10) as executor:
        for r, dst in pending:
            if dst.exists() and digest(dst) == r["lfs"]["oid"]:
                continue
            parts = list(
                executor.map(
                    part, [(r, dst, i, min(i + size, r["size"]) - 1) for i in range(0, r["size"], size)]
                )
            )
            with tempfile.NamedTemporaryFile(dir=DIR, delete=False) as stream:
                tmp = Path(stream.name)
                for p in parts:
                    with p.open("rb") as f:
                        shutil.copyfileobj(f, stream)
            if digest(tmp) != r["lfs"]["oid"]:
                tmp.unlink()
                raise ValueError("assembled registry SHA-256 mismatch")
            tmp.replace(dst)
            for p in parts:
                p.unlink()
            print("verified ranged public registry", dst.name, flush=True)


if __name__ == "__main__":
    metadata()
