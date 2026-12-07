"""Register positions 129–512 and read their original anonymous texts with the frozen V1 readers."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path

from files import DATA, LOCAL, checked, digest, dump, file_hash, jsonl, order, read_rows
from formal import DEADLINE, INPUTS, OUT, SCHEMAS, folder, policy, request
from pilot2 import checked_records, run_packets
from seal2027 import seal as verify_original

EDITION = "iclr-2027"
BASE = folder(EDITION)
EX = BASE / "v1-512"
SOURCE = DATA / EDITION
CACHE = LOCAL / "formal"
OLD_N, N = 128, 512
ORIGINAL = "d3ccb23df4eb13f9b4b7acd7dd25f575000b417dba2784d5a0b77fbe899f9084"
CALL = "v1-512-iclr-2027-"


def load(path):
    return json.loads(path.read_bytes())


def save_or_check(path, obj):
    if not path.exists():
        dump(path, obj)
    elif load(path) != obj:
        raise ValueError(f"registered artifact differs: {path.name}")


def source_roster():
    old = load(BASE / "lock.json")
    rows = read_rows(checked(SOURCE / "roster.jsonl.gz", old["roster_sha256"]))
    if (
        len(rows) != 2048
        or len({r["id"] for r in rows}) != len(rows)
        or len({r["blind_id"] for r in rows}) != len(rows)
        or rows != sorted(rows, key=lambda r: order("ICLR 2027", r["id"]))
        or [r["blind_id"] for r in rows[:OLD_N]] != old["roster"]
    ):
        raise ValueError("reserve or original prefix changed")
    return rows[:N]


def bind_text(row, expected_hash):
    if (
        set(row) != {"blind_id", "introduction", "content_sha256"}
        or row["content_sha256"] != expected_hash
        or digest(row["introduction"].encode()) != expected_hash
    ):
        raise ValueError("anonymous input columns or text changed")
    return dict(
        blind_id=row["blind_id"], body_sha256=expected_hash, body=row["introduction"]
    )


def prompt_hashes(packet):
    return {k: digest(request(k, packet).encode()) for k in SCHEMAS}


def register():
    verify_original()
    if load(BASE / "timestamp.json")["sha256"] != ORIGINAL:
        raise ValueError("unexpected parent seal")
    old = load(BASE / "lock.json")
    checked(OUT / "freeze.json", old["protocol"])
    roster = source_roster()
    inputs = read_rows(checked(SOURCE / INPUTS, old["input_sha256"]))
    by = {x["blind_id"]: x for x in inputs}
    packets = []
    for row in roster[OLD_N:]:
        key = row["blind_id"]
        if (key in by) != (row["status"] == "ready"):
            raise ValueError("input availability mismatch")
        if key in by:
            packet = bind_text(by[key], row["content_sha256"])
            packets.append(
                dict(blind_id=key, body_sha256=packet["body_sha256"], prompts=prompt_hashes(packet))
            )
    packets.sort(key=lambda p: digest(("formal-reader-order-v1|" + p["blind_id"]).encode()))
    lock = dict(
        edition=EDITION,
        parent_sha256=ORIGINAL,
        parent_lock_sha256=file_hash(BASE / "lock.json"),
        freeze_sha256=old["protocol"],
        supplement_sha256=file_hash(EX / "protocol.md"),
        runner_sha256=file_hash(Path(__file__)),
        input_sha256=old["input_sha256"],
        roster_sha256=old["roster_sha256"],
        positions=[OLD_N + 1, N],
        roster=[r["blind_id"] for r in roster[OLD_N:]],
        packets=packets,
    )
    save_or_check(EX / "lock.json", lock)
    # Unlike the reader whitelist, this public inventory also carries original PDF locators.
    jsonl(EX / "roster-512.jsonl.gz", (dict(position=i, **r) for i, r in enumerate(roster, 1)))
    print(f"Registered {N} positions, {len(packets)} new anonymous texts", flush=True)


def packets():
    lock = load(EX / "lock.json")
    checked(Path(__file__), lock["runner_sha256"])
    checked(EX / "protocol.md", lock["supplement_sha256"])
    checked(OUT / "freeze.json", lock["freeze_sha256"])
    if load(OUT / "freeze.json") != policy():
        raise ValueError("V1 reader changed")
    old = load(checked(BASE / "lock.json", lock["parent_lock_sha256"]))
    permitted = set(lock["roster"])
    if (
        lock["parent_sha256"] != ORIGINAL
        or lock["positions"] != [OLD_N + 1, N]
        or len(permitted) != N - OLD_N
        or permitted.intersection(old["roster"])
    ):
        raise ValueError("invalid incremental window")
    by = {
        r["blind_id"]: r
        for r in read_rows(checked(SOURCE / INPUTS, lock["input_sha256"]))
        if r["blind_id"] in permitted
    }
    if len(lock["packets"]) != len(by) or {p["blind_id"] for p in lock["packets"]} != set(by):
        raise ValueError("unregistered or missing blind input")
    result = []
    for item in lock["packets"]:
        packet = bind_text(by[item["blind_id"]], item["body_sha256"])
        if prompt_hashes(packet) != item["prompts"]:
            raise ValueError("frozen request changed")
        result.append(packet)
    return result


def answers(line, rows):
    return checked_records(
        EX / (line + ".jsonl.gz"), rows, lambda r: request(line, r), SCHEMAS[line]
    )


def run(line):
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / (CALL + line + ".lock")).open("a+") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = packets()
        done = answers(line, rows)
        if len(done) == len(rows):
            return
        if datetime.now(timezone.utc) >= DEADLINE:
            raise ValueError("pre-notification prediction cutoff reached")
        run_packets(
            rows, done, name=CALL + line, prompt_for=lambda r: request(line, r),
            schema=SCHEMAS[line], cache_dir=CACHE, output=EX / (line + ".jsonl.gz"),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["register", *SCHEMAS])
    action = parser.parse_args().action
    if action == "register":
        register()
    else:
        run(action)
