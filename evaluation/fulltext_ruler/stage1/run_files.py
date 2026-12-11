"""Immutable Stage 1A inputs and a separate, resumable Stage 1B run."""

import json
import os
import sys
from pathlib import Path
from .common import OUT as ARCHIVE, RUN, ROOT, read, sha, write
from ..data import FORBIDDEN, bound_file, digest, guarded

COHORT_SHA = "b4f1c59a0945461ca67d5a7061dd7436878435f2ca2c148bf165c0d9ba5c5e70"
CARDS_SHA = "8c2b9b60f3f6b001b4c97dcb0fb0499361a13d12ff10f4256922f912fb103d0b"
ARCHIVED_MANIFEST = "38509aae1268d5f196cba06f1dd84d817e5b6133d8436a14e450b7568ebb6a36"
AUDIT_SHA = "9f4cc5c221d26917cd22f4ca5efd4a3a24d62db097c8bae5346ff5be89ced27e"


def implementation_sha():
    here = ROOT / "evaluation/fulltext_ruler"
    parts = [
        here / s
        for s in (
            "stage1b.py",
            "engineering.py",
            "statistics.py",
            "test_stage0.py",
            "test_stage1.py",
            "test_stage1b.py",
            "stage1/run_files.py",
            "stage1/bootstrap.py",
            "stage1/protocol.py",
            "stage1/experiment.py",
            "stage1/evaluation.py",
            "stage1/v1_control.py",
            "stage1/dispatch.py",
            "stage1/billing.py",
            "stage1/verify_run.py",
        )
    ]
    return sha("".join(digest(p) for p in parts).encode())


def require_ready(directory):
    from ..data import digest

    verification = read(directory / "audit/verification.json")
    tests = read(directory / "audit/tests.json")
    if (
        tests.get("exit_code") != 0
        or not tests.get("tests")
        or tests["passed"] != tests["tests"]
        or tests.get("implementation_sha256") != implementation_sha()
        or verification.get("passed") is not True
        or verification.get("requests") != 902
        or verification.get("manifest_sha256") != digest(directory / "request-manifest.json")
        or verification.get("cohort_sha256") != COHORT_SHA
        or verification.get("cards_sha256") != CARDS_SHA
    ):
        raise ValueError("a complete frozen plan and passing offline test suite are required")


def protect():
    def block(event, args):
        if (
            event
            not in {
                "open",
                "os.listdir",
                "os.scandir",
                "os.remove",
                "os.rename",
                "os.mkdir",
                "os.rmdir",
                "os.symlink",
                "os.link",
                "os.chmod",
                "os.utime",
            }
            or not args
        ):
            return
        locations = args[:2] if event in {"os.rename", "os.link", "os.symlink"} else args[:1]
        writing = event not in {"open", "os.scandir", "os.listdir"} or (
            event == "open"
            and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        )
        for x in locations:
            if not isinstance(x, (str, bytes)):
                continue
            p = Path(os.path.abspath(os.fsdecode(x)))
            if any(p.is_relative_to(f) for f in (*FORBIDDEN, ROOT / "publication_review")) or (
                writing and p.is_relative_to(ARCHIVE)
            ):
                raise PermissionError("protected research input")

    sys.addaudithook(block)


def snapshot():
    from .cohorts import validate_cohorts

    summary = read(ARCHIVE / "summary.json")

    def copy(name, checksum):
        path = bound_file(ARCHIVE, name, checksum)
        dest = guarded(RUN / name)
        if dest.exists():
            if digest(dest) != checksum:
                raise ValueError("changed input copy " + name)
        else:
            raw = path.read_bytes()
            if sha(raw) != checksum:
                raise ValueError("input changed during copy")
            write(dest, raw, raw=True)

    for name, h in (
        ("cohorts.lock.json", COHORT_SHA),
        ("cards.json", CARDS_SHA),
        ("audit/retrieval.json", AUDIT_SHA),
        ("human-and-anchors.json", summary["file_sha256"]["human-and-anchors.json"]),
    ):
        copy(name, h)
    bound_file(ARCHIVE, "request-manifest.json", ARCHIVED_MANIFEST)
    rows = read(RUN / "cohorts.lock.json")["papers"]
    validate_cohorts(
        [p for p in rows if p["cohort"] == "main"],
        [p for p in rows if p["cohort"] == "pdf"],
        [p for p in rows if p["stability"]],
    )
    for p in rows:
        copy("packets/" + p["blind_id"] + ".json", p["packet_sha256"])
    assert len(rows) == 117 and sum(map(len, read(RUN / "cards.json").values())) == 926
    return rows
