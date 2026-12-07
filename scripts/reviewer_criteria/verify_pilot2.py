"""Replay the second pilot in a temporary historical-only checkout, with sockets denied."""

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from files import DATA, LOCAL, ROOT, checked, digest, dump, file_hash, read_rows
from pilot2 import DIMS, NAMES, OLD, OUT, OUTPUTS, evidence_packets, inputs, records

GENERATED = ("results.json", "papers.jsonl.gz", "report.md")
RAW = (
    "inputs.jsonl.gz",
    "frame.jsonl.gz",
    "selection.json",
    "lock.json",
    "rubric.md",
    *OUTPUTS.values(),
)
HISTORICAL_SCRIPT = """import runpy, sys
def deny_network(event, args):
    if event.startswith("socket."):
        raise RuntimeError("network disabled during historical replay")
sys.addaudithook(deny_network)
sys.path.insert(0, sys.argv[1])
runpy.run_path(sys.argv[2], run_name="__main__")
"""


def capture():
    logs = []
    allowed = {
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
    for path in sorted((LOCAL / "historical-pilot2/attempts").glob("*/*.json")):
        meta = json.loads(path.read_bytes())
        logs.append({k: v for k, v in meta.items() if k in allowed})
    if not logs:
        raise ValueError("no local transport attempts")
    dump(OUT / "attempts.json", logs)


def verify_transport(rows, packets):
    logs = json.loads((OUT / "attempts.json").read_bytes())
    counter = Counter(x["status"] for x in logs)
    archive = [
        (r, NAMES[stage])
        for stage, material in (("score", rows), ("evidence", packets))
        for r in records(stage, material).values()
    ]
    expected = {(r["blind_id"], name) for r, name in archive}
    if (
        expected != {(x["paper"], x["call"]) for x in logs}
        or counter["started"]
        or counter["completed"] != len(expected)
    ):
        raise ValueError("incomplete transport history")
    for r, name in archive:
        matches = [
            x
            for x in logs
            if x["paper"] == r["blind_id"]
            and x["call"] == name
            and x["status"] == "completed"
        ]
        if (
            len(matches) != 1
            or any(matches[0].get(k) != v for k, v in r["transport"].items())
            or not r["transport"]["usage"]
            or set(r["transport"]["client_item_types"])
            - {"agent_message", "reasoning", "plan_update"}
        ):
            raise ValueError("mismatched or non-isolated model call")
    return dict(counter)


def verify_selection(rows):
    selection = json.loads((OUT / "selection.json").read_bytes())
    frame = read_rows(OUT / "frame.jsonl.gz")

    def sortkey(k):
        return digest((selection["selection_salt"] + k).encode())

    selected = []
    ids = [r["id"] for r in frame]
    if len(ids) != len(set(ids)) or ids != sorted(ids, key=sortkey):
        raise ValueError("invalid ordered draw frame")
    for stratum, attempts in selection["strata"].items():
        queue = [r["id"] for r in frame if r["stratum"] == stratum]
        chosen = [k for k, status in attempts if status == "included"]
        if (
            [k for k, _ in attempts] != queue[: len(attempts)]
            or len(chosen) != 10
            or attempts[-1][1] != "included"
        ):
            raise ValueError("unexpected pre-scoring selection")
        selected.extend(chosen)
    used = {r["id"] for r in read_rows(DATA / "historical/reviews.jsonl.gz")}
    used.update(
        r["forum_id"] for r in read_rows(DATA / "historical/anchored_cases.jsonl.gz")
    )
    if used.intersection(selected) or sorted(selected, key=sortkey) != [
        r["id"] for r in rows
    ]:
        raise ValueError("overlapping or mismatched second pilot")
    return len(frame)


def verify():
    rows = inputs()
    nframe = verify_selection(rows)
    readings = records("score", rows)
    packets = evidence_packets(rows, readings)
    transport = verify_transport(rows, packets)
    membership = [(member, p["dimension"]) for p in packets for member in p["members"]]
    if len(set(membership)) != len(membership) or any(
        len(set(p["members"])) != len(p["members"]) for p in packets
    ):
        raise ValueError("audit saw another dimension from the same paper")
    prior_lock = json.loads((OLD / "lock.json").read_bytes())
    checked(OLD / "inputs.jsonl.gz", prior_lock["inputs_sha256"])
    prior_sha = {p.name: file_hash(p) for p in sorted(OLD.iterdir()) if p.is_file()}
    with tempfile.TemporaryDirectory(prefix="historical-pilot2-replay-") as name:
        temp = Path(name)

        def copy(path):
            target = temp / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)

        for file in RAW:
            copy(OUT / file)
        for file in ("inputs.jsonl.gz", "lock.json", "results.json"):
            copy(OLD / file)
        src = Path(__file__).resolve().parent
        for file in ("files.py", "pilot.py", "pilot2.py", "pilot2_report.py"):
            copy(src / file)
        src2 = temp / src.relative_to(ROOT)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                HISTORICAL_SCRIPT,
                str(src2),
                str(src2 / "pilot2_report.py"),
            ],
            cwd=temp,
            check=True,
            capture_output=True,
        )
        for file in GENERATED:
            checked(temp / (OUT / file).relative_to(ROOT), file_hash(OUT / file))
    proof = dict(
        local_inputs="only registered historical inputs/protocol, original scores and quote-only audit, and the first historical pilot's inputs, lock and aggregate",
        network="Python socket opens denied in replay; no model client or formal inputs present",
        source_frame=nframe,
        scoring_calls=len(readings),
        evidence_calls=len(packets),
        audited_items=len(membership),
        audit_dimensions=list(DIMS),
        transport=transport,
        preserved_first_pilot=prior_sha,
        raw={n: file_hash(OUT / n) for n in (*RAW, "attempts.json")},
        reproduced={n: file_hash(OUT / n) for n in GENERATED},
    )
    dump(OUT / "verification.json", proof)
    print(
        "byte-identical offline replay:", ", ".join(GENERATED), "transport", transport
    )


def verify_sources():
    import pilot2_sources

    with tempfile.TemporaryDirectory(prefix="historical-source-replay-") as name:
        dest = Path(name)
        shutil.copyfile(OUT / "frame.jsonl.gz", dest / "frame.jsonl.gz")
        # draw() uses the historical source cache or re-fetches the same pinned ZIP members.
        saved = pilot2_sources.OUT
        try:
            pilot2_sources.OUT = dest
            pilot2_sources.draw()
        finally:
            pilot2_sources.OUT = saved
        for item in ("selection.json", "inputs.jsonl.gz"):
            checked(dest / item, file_hash(OUT / item))
    print("source members reproduce the exact registered inputs and selection")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--capture-attempts", action="store_true")
    mode.add_argument("--sources", action="store_true")
    args = ap.parse_args()
    if args.capture_attempts:
        capture()
    elif args.sources:
        verify_sources()
    else:
        verify()
