"""Verify every final-pilot call and repeat the report with no network or formal cohorts."""

import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from files import LOCAL, ROOT, checked, dump, file_hash, read_rows
from pilot3 import DIMS, FILES, NAMES, OUT, PREVIOUS, inputs, packets_for, records
from verify_pilot2 import GENERATED, HISTORICAL_SCRIPT

RAW = ("inputs.jsonl.gz", "selection.json", "lock.json", "rubric.md", *FILES.values())


def capture():
    keep = {
        "paper",
        "call",
        "request_sha256",
        "started_utc",
        "status",
        "model",
        "effort",
        "client_item_types",
        "usage",
    }
    logs = []
    for path in sorted((LOCAL / "historical-pilot3/attempts").glob("*/*.json")):
        record = json.loads(path.read_bytes())
        logs.append({k: v for k, v in record.items() if k in keep})
    if not logs:
        raise ValueError("no attempt records")
    dump(OUT / "attempts.json", logs)


def transport():
    rows = inputs()
    readings = records("score", rows)
    needed = {}
    n = {}
    for stage, name in NAMES.items():
        packets = packets_for(stage, rows, readings)
        archive = records(stage, packets)
        if len(archive) != len(packets):
            raise ValueError("incomplete archive for " + stage)
        n[stage] = len(archive)
        for k, r in archive.items():
            needed[k, name] = r["transport"]
        if stage != "score":
            for p in packets:
                if len(p["members"]) != len(set(p["members"])):
                    raise ValueError(
                        "multiple items from the same paper in one audit call"
                    )
                allowed = (
                    {"slot", "level", "quotes"}
                    if stage == "evidence"
                    else {"slot", "introduction", "scope", "results"}
                )
                if any(set(item) != allowed for item in p["items"]):
                    raise ValueError("unexpected fields exposed to an audit reader")
    logs = json.loads((OUT / "attempts.json").read_bytes())
    states = Counter(x["status"] for x in logs)
    if (
        states["started"]
        or {(x["paper"], x["call"]) for x in logs} != needed.keys()
        or states["completed"] != len(needed)
    ):
        raise ValueError("incomplete or unexpected historical call")
    for key, meta in needed.items():
        match = [
            x
            for x in logs
            if (x["paper"], x["call"]) == key and x["status"] == "completed"
        ]
        if (
            len(match) != 1
            or any(match[0].get(k) != v for k, v in meta.items())
            or not meta["usage"]
            or set(meta["client_item_types"])
            - {"agent_message", "reasoning", "plan_update"}
        ):
            raise ValueError("attempt log differs from raw response or tool isolation")
    return dict(counts=n, attempt_status=dict(states))


def independently_count_pairs():
    rows = {r["blind_id"]: r for r in read_rows(OUT / "inputs.jsonl.gz")}
    stats = json.loads((OUT / "results.json").read_bytes())
    items = read_rows(OUT / "papers.jsonl.gz")
    valid_ids = {p["blind_id"] for p in items if p["valid"]}
    grades = []
    matched = 0
    for r in read_rows(OUT / FILES["score"]):
        ans = r["response"]
        for d in DIMS:
            for quote in ans["judgments"][d]["quotes"]:
                text = rows[r["blind_id"]]["body"]
                i = text.find(quote)
                matched += (
                    bool(quote.strip()) and i >= 0 and text.find(quote, i + 1) < 0
                )
        if r["blind_id"] in valid_ids:
            grades.append([ans["judgments"][d]["level"] for d in DIMS])
    pairs = list(combinations(grades, 2))
    counted = sum(sum(a) == sum(b) for a, b in pairs)
    if (len(grades), len(pairs), counted, matched) != (
        stats["valid"],
        stats["ties"]["all"],
        stats["ties"]["raw_tied"],
        stats["matched"],
    ):
        raise ValueError("independent pair or exact quote count differs")


def verify():
    calls = transport()
    independently_count_pairs()
    scripts = (
        "files.py",
        "pilot.py",
        "pilot2.py",
        "pilot2_report.py",
        "pilot3_sources.py",
        "pilot3.py",
        "pilot3_report.py",
    )
    with TemporaryDirectory(prefix="last-historical-pilot-") as td:
        temp = Path(td)

        def copy(path):
            dst = temp / path.relative_to(ROOT)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dst)

        for f in RAW:
            copy(OUT / f)
        for previous in PREVIOUS:
            for f in ("inputs.jsonl.gz", "readings.jsonl.gz", "lock.json"):
                copy(previous / f)
        for f in ("frame.jsonl.gz", "selection.json", "results.json"):
            copy(PREVIOUS[1] / f)
        source = Path(__file__).resolve().parent
        for f in scripts:
            copy(source / f)
        s = temp / source.relative_to(ROOT)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                HISTORICAL_SCRIPT,
                str(s),
                str(s / "pilot3_report.py"),
            ],
            cwd=temp,
            capture_output=True,
            check=True,
        )
        for f in GENERATED:
            checked(temp / (OUT / f).relative_to(ROOT), file_hash(OUT / f))
    dump(
        OUT / "verification.json",
        dict(
            **calls,
            independent="Network-disabled historical-only replay, exact quote matching and independent direct enumeration of all valid-paper pairs",
            raw_sha256={f: file_hash(OUT / f) for f in (*RAW, "attempts.json")},
            replayed_sha256={f: file_hash(OUT / f) for f in GENERATED},
        ),
    )
    print("verified isolated calls and byte-identical offline outputs", calls)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture-attempts", action="store_true")
    capture() if ap.parse_args().capture_attempts else verify()
