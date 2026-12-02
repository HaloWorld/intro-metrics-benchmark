"""Recover the inputs used in round 1. Only the 30 fixed calibration IDs are eligible."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlencode


ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local"
RECOVERY = json.loads((ROOT / "data/recovery.json").read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(url, dest):
    subprocess.run([
        "curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
        "--proto-redir", "=https", "--connect-timeout", "10", "--max-time", "300",
        "--retry", "1", "--output", str(dest), url,
    ], check=True, capture_output=True, text=True)


def recover_text(paper, temp, pinned):
    archive = RECOVERY["text_archive"]
    query = urlencode({
        "dataset": archive["dataset"], "config": archive["config"], "split": archive["split"],
        "where": "\"pdf_sha256\"='" + paper["pdf_sha256"] + "'",
        "length": "2",
    })
    download("https://datasets-server.huggingface.co/filter?" + query, temp)
    rows = json.loads(temp.read_text(encoding="utf-8"))["rows"]
    if len(rows) != 1:
        raise ValueError("expected one archival row for these PDF bytes")
    row = rows[0]["row"]
    if (row["paper_id"] != pinned["paper_id"] or row["pdf_sha256"] != paper["pdf_sha256"]
            or row["text_sha256"] != pinned["text_sha256"]):
        raise ValueError("archive identity or source digest changed")
    temp.write_bytes(row["text"].encode("utf-8"))


def fetch(paper):
    paper_id = paper["id"]
    pinned = RECOVERY["text_archive"]["papers"].get(paper_id)
    if pinned:
        target = LOCAL / "archive" / f"{paper_id}.txt"
        expected = pinned["text_sha256"]
        urls = [None]
    else:
        target = LOCAL / "pdfs" / f"{paper_id}.pdf"
        expected = paper["pdf_sha256"]
        urls = []
        if paper_id in RECOVERY["pdf_mirrors"]:
            urls.append(RECOVERY["pdf_mirrors"][paper_id])
        urls.append(paper["pdf_url"])
    if target.is_file() and digest(target) == expected:
        return paper_id, "cached"
    target.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        dest = Path(tmp) / "source"
        for url in urls:
            try:
                if pinned:
                    recover_text(paper, dest, pinned)
                else:
                    download(url, dest)
                if digest(dest) != expected:
                    raise ValueError("unexpected file digest")
                dest.replace(target)
                return paper_id, "verified"
            except subprocess.CalledProcessError as exc:
                errors.append(exc.stderr.strip() or str(exc))
            except (OSError, ValueError, KeyError) as exc:
                errors.append(str(exc))
    return paper_id, " | ".join(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="optional subset of calibration IDs")
    args = parser.parse_args()
    papers = [p for p in json.loads((ROOT / "data/papers.json").read_text()) if p["group"] == "校准"]
    if set(args.ids) - {p["id"] for p in papers}:
        parser.error("Only registered calibration IDs may be fetched")
    failures = []
    with ThreadPoolExecutor(max_workers=4) as workers:
        for paper_id, status in workers.map(fetch, (p for p in papers if not args.ids or p["id"] in args.ids)):
            print(paper_id, status, flush=True)
            if status not in ("verified", "cached"):
                failures.append(paper_id)
    raise SystemExit(bool(failures))
