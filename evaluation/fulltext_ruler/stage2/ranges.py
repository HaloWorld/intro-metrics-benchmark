"""Verified, resumable HTTP ranges for large public Kaggle archives."""

from concurrent.futures import ThreadPoolExecutor
import re
import time
from urllib.request import Request, urlopen
from .common import output

CHUNK = 8 * 1024 * 1024


def probe(url):
    with urlopen(
        Request(url, headers={"Range": "bytes=0-0", "User-Agent": "arxiv-historical-replay/2"}),
        timeout=30,
    ) as f:
        rg = f.headers.get("Content-Range", "")
        if f.status != 206 or not re.fullmatch(r"bytes 0-0/\d+", rg):
            raise ValueError("archive endpoint did not verify ranges")
        return int(rg.split("/")[-1]), f.geturl()


def download(url, path):
    n, remote = probe(url)
    tmp = path.with_suffix(".transfer")
    folder = output("public/ranges/" + path.stem + "/marker").parent

    def piece(lo):
        hi = min(n, lo + CHUNK) - 1
        p = folder / str(lo)
        if p.exists() and p.stat().st_size == hi - lo + 1:
            return p
        if tmp.exists() and tmp.stat().st_size > hi:
            with tmp.open("rb") as f:
                f.seek(lo)
                b = f.read(hi - lo + 1)
        else:
            for i in range(4):
                try:
                    req = Request(
                        remote,
                        headers={
                            "Range": f"bytes={lo}-{hi}",
                            "User-Agent": "arxiv-historical-replay/2",
                        },
                    )
                    with urlopen(req, timeout=75) as f:
                        if f.status != 206 or f.headers.get("Content-Range") != f"bytes {lo}-{hi}/{n}":
                            raise ValueError("range proof failed")
                        b = f.read(hi - lo + 2)
                    break
                except (OSError, ValueError):
                    if i == 3:
                        raise
                    time.sleep(2 + i)
        if len(b) != hi - lo + 1:
            raise ValueError("truncated range")
        q = p.with_suffix(".tmp")
        q.write_bytes(b)
        q.replace(p)
        return p

    with ThreadPoolExecutor(8) as pool:
        parts = list(pool.map(piece, range(0, n, CHUNK)))
    assembled = path.with_suffix(".assembled")
    import shutil

    with assembled.open("wb") as f:
        for p in parts:
            with p.open("rb") as q:
                shutil.copyfileobj(q, f)
    if assembled.stat().st_size != n:
        raise ValueError("assembled length mismatch")
    return assembled


if __name__ == "__main__":
    print(
        probe(
            "https://api.kaggle.com/v1/datasets/download/Cornell-University/arxiv?datasetVersionNumber=96"
        )[0],
        flush=True,
    )
