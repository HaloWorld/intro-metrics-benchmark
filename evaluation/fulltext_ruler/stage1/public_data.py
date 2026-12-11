"""Only public GET endpoints for input acquisition. No model client or credentials."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit

from .common import OUT, read, sha, write
from ..data import guarded

HOSTS = {
    "export.arxiv.org",
    "arxiv.org",
    "api.openalex.org",
    "api.crossref.org",
    "api.datacite.org",
    "api.openreview.net",
    "api2.openreview.net",
    "huggingface.co",
    "api.github.com",
    "raw.githubusercontent.com",
    "api.kaggle.com",
}


def fetch(url, path, *, byte_range=None, timeout=45, maxsize=10_000_000):
    if urlsplit(url).hostname not in HOSTS or urlsplit(url).scheme != "https":
        raise ValueError("unapproved public source")
    path = guarded(path)
    if not path.is_relative_to(OUT):
        raise ValueError("cache outside run")
    if path.is_file():
        return path
    if os.environ.get("FULLTEXT_SNAPSHOT_OFFLINE") == "1":
        raise OSError("uncached public source in offline replay")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        dst = Path(tmp) / "body"
        hdr = Path(tmp) / "headers"
        cmd = [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--max-time",
            str(timeout),
            "--connect-timeout",
            "12",
            "--max-filesize",
            str(maxsize),
            "--user-agent",
            "AcademicFulltextAudit/1.0",
            "-D",
            str(hdr),
            "--output",
            str(dst),
        ]
        if byte_range:
            cmd += ["--range", f"{byte_range[0]}-{byte_range[1]}"]
        rr = subprocess.run(cmd + [url], capture_output=True)
        if rr.returncode:
            raise OSError(rr.stderr.decode(errors="replace")[-260:])
        if byte_range:
            headers = hdr.read_text(errors="replace").lower()
            a, b = byte_range
            if (
                not re.search(rf"content-range:\s*bytes {a}-{b}/", headers)
                or dst.stat().st_size != b - a + 1
            ):
                raise ValueError("unverified HTTP range")
        if not dst.stat().st_size or dst.stat().st_size > maxsize:
            raise ValueError("invalid public response size")
        dst.replace(path)
    return path
