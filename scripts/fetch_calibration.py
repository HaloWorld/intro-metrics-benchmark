"""Cache only the 30 historical calibration PDFs. Accept exact historical bytes."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "local" / "pdfs"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(paper):
    paper_id = paper["id"]
    target = CACHE / f"{paper_id}.pdf"
    if target.exists() and digest(target) == paper["pdf_sha256"]:
        return paper_id, "cached"
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        download = Path(tmp) / "source.pdf"
        cmd = ["curl", "--fail", "--silent", "--show-error", "--location",
               "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "10",
               "--max-time", "300", "--retry", "1", "--output", str(download), paper["pdf_url"]]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode:
            return paper_id, proc.stderr.strip().splitlines()[-1]
        actual = digest(download)
        if actual != paper["pdf_sha256"]:
            return paper_id, f"SHA-256 mismatch ({actual})"
        download.replace(target)
    return paper_id, "verified"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="optional subset of calibration IDs")
    args = parser.parse_args()
    papers = [p for p in json.loads((ROOT / "data/papers.json").read_text()) if p["group"] == "校准"]
    if set(args.ids) - {p["id"] for p in papers}:
        parser.error("Only registered calibration IDs may be fetched")
    CACHE.mkdir(parents=True, exist_ok=True)
    failures = []
    with ThreadPoolExecutor(max_workers=4) as workers:
        for paper_id, status in workers.map(fetch, (p for p in papers if not args.ids or p["id"] in args.ids)):
            print(paper_id, status, flush=True)
            if status not in ("verified", "cached"):
                failures.append(paper_id)
    raise SystemExit(bool(failures))
