"""Fetch only published conference metadata and dated OpenReview snapshots."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
DIRECTORY = ROOT / "local/peer-tier-benchmark/sources"
COMMIT = "d1108198e1858092e51ad7b3e0a602fce5c0b16d"
ARCHIVE = f"https://raw.githubusercontent.com/papercopilot/openreview/{COMMIT}/venues/iclr/"
SNAPS = {
    2024: ("iclr2024/iclr2024.11102023.jsonl.zst", "5584697233d2a413092e51551d47afcc59d4b06c"),
    2025: ("iclr2025/iclr2025.11122024.jsonl.zst", "3def3ff7a5f665eb7a4dd0edb65675dd78f4fd09"),
    2026: ("iclr2026/iclr2026.11132025.02.jsonl.zst", "b5f4762682f13998df3c459189ab1952da6e29fa"),
}
URLS = {f"early-{y}.zst": (ARCHIVE+p,sha) for y,(p,sha) in SNAPS.items()}
for year in (2024, 2025, 2026):
    URLS[f"program-{year}.json"] = (f"https://iclr.cc/static/virtual/data/iclr-{year}-orals-posters.json", None)
URLS["program-2026.html"] = ("https://iclr.cc/virtual/2026/papers.html", None)
URLS["final-2026.pointer"] = (ARCHIVE+"iclr2026.jsonl.zst", "eb1a1e6764f52d26d95df763090ab3690ea9a883")
URLS["final-2026.zst"] = (f"https://media.githubusercontent.com/media/papercopilot/openreview/{COMMIT}/venues/iclr/iclr2026.jsonl.zst", None)


def download(item):
    name, (url, blob) = item
    target = DIRECTORY / name
    if target.exists():
        content = target.read_bytes()
    else:
        req = urllib.request.Request(url, headers={"User-Agent":"PeerTierBenchmark/1.0 (academic research)"})
        with urllib.request.urlopen(req, timeout=45) as stream:
            content = stream.read(80_000_001)
        if len(content) > 80_000_000:
            raise ValueError(f"oversize: {name}")
    if blob and hashlib.sha1(f"blob {len(content)}\0".encode()+content).hexdigest() != blob:
        raise ValueError(f"pinned Git blob mismatch: {name}")
    if name == "final-2026.zst":
        pointer = download(("final-2026.pointer", URLS["final-2026.pointer"]))
        spec = (DIRECTORY / pointer["name"]).read_text().splitlines()
        if (f"oid sha256:{hashlib.sha256(content).hexdigest()}" not in spec or
                f"size {len(content)}" not in spec):
            raise ValueError("pinned LFS content mismatch")
    if name.endswith(".json"):
        obj=json.loads(content)
        if not isinstance(obj,(dict,list)):
            raise ValueError(f"invalid conference response: {name}")
    if name.endswith(".html") and b"ICLR 2026 Papers" not in content:
        raise ValueError(f"unexpected HTML: {name}")
    if not target.is_file():
        tmp=target.with_suffix(target.suffix+".part")
        tmp.write_bytes(content)
        tmp.replace(target)
    return dict(name=name,url=url,bytes=len(content),sha256=hashlib.sha256(content).hexdigest(),git_blob=blob)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names",nargs="*")
    args=parser.parse_args()
    DIRECTORY.mkdir(parents=True,exist_ok=True)
    names=args.names or [n for n in URLS if n != "final-2026.pointer"]
    items=[(n,URLS[n]) for n in names]
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={n:pool.submit(download,(n,v)) for n,v in items}
        failures=[]
        for n,f in futures.items():
            try:
                print(json.dumps(f.result()),flush=True)
            except (OSError,ValueError) as exc:
                failures.append(n)
                print(f"{n}: {exc}",flush=True)
    if failures:
        raise SystemExit(1)


if __name__=="__main__":
    main()
