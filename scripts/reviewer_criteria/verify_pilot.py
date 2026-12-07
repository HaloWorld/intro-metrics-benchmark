"""Replay the registered pilot in a directory containing only historical inputs."""

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from files import LOCAL, ROOT, dump, file_hash, read_rows
from pilot import PILOT, REPORT


def capture_attempts():
    records = []
    for f in sorted((LOCAL / "historical-pilot/attempts").glob("*/*.json")):
        log = json.loads(f.read_bytes())
        row = {
            key: log.get(key)
            for key in (
                "paper",
                "request_sha256",
                "started_utc",
                "status",
                "model",
                "effort",
                "client_item_types",
                "usage",
            )
        }
        records.append(row)
    if not records:
        raise ValueError("missing historical transport log")
    dump(PILOT / "attempts.json", records)


def verify():
    log = json.loads((PILOT / "attempts.json").read_bytes())
    calls = read_rows(PILOT / "readings.jsonl.gz")
    outcomes = Counter(r["status"] for r in log)
    if outcomes.get("started") or {r["paper"] for r in log} != {
        r["blind_id"] for r in calls
    }:
        raise ValueError("incomplete transport audit")
    for r in calls:
        if r["response"]:
            matches = [
                x
                for x in log
                if x["paper"] == r["blind_id"]
                and x["status"] == "completed"
                and x["request_sha256"] == r["transport"]["request_sha256"]
            ]
            if len(matches) != 1 or not matches[0]["usage"]:
                raise ValueError("missing unique completed request")
    scripts = ["files.py", "pilot.py", "pilot_report.py"]
    artifacts = [
        "inputs.jsonl.gz",
        "lock.json",
        "readings.jsonl.gz",
        "case_review.json",
    ]
    outputs = [
        PILOT / "papers.jsonl.gz",
        PILOT / "results.json",
        PILOT / "papers.md",
        REPORT / "pilot_report.md",
    ]
    with tempfile.TemporaryDirectory(prefix="historical-only-replay-") as temp:
        root = Path(temp)
        src = root / "scripts/reviewer_criteria"
        src.mkdir(parents=True)
        pr = root / PILOT.relative_to(ROOT)
        pr.mkdir(parents=True)
        for script in scripts:
            shutil.copyfile(ROOT / "scripts/reviewer_criteria" / script, src / script)
        for name in artifacts:
            shutil.copyfile(PILOT / name, pr / name)
        shutil.copyfile(REPORT / "candidate.md", pr.parent / "candidate.md")
        for cmd in ([src / "pilot.py", "summarize"], [src / "pilot_report.py"]):
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    "import runpy,sys\n"
                    "def deny_network(event,args):\n"
                    " if event.startswith('socket.'): raise RuntimeError('offline replay')\n"
                    "sys.addaudithook(deny_network)\n"
                    "sys.path.insert(0,sys.argv[1]);sys.argv=sys.argv[2:];runpy.run_path(sys.argv[0],run_name='__main__')",
                    str(src),
                    *map(str, cmd),
                ],
                cwd=root,
                check=True,
                capture_output=True,
            )
        for expected in outputs:
            if file_hash(root / expected.relative_to(ROOT)) != file_hash(expected):
                raise ValueError(f"Independent replay differs: {expected.name}")
    proof = dict(
        local_inputs="only historical anonymous texts, pilot rule, preserved responses and four case notes",
        network="Python socket operations denied in child processes",
        attempts=len(log),
        unique_papers=len(calls),
        transport=dict(outcomes),
        retries=len(log) - len(calls),
        outputs={str(p.relative_to(REPORT)): file_hash(p) for p in outputs},
    )
    dump(PILOT / "verification.json", proof)
    print(
        "Historical-only replay reproduced",
        len(outputs),
        "files; transport:",
        outcomes,
        "retries:",
        proof["retries"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture-attempts", action="store_true")
    args = p.parse_args()
    if args.capture_attempts:
        capture_attempts()
    else:
        verify()
