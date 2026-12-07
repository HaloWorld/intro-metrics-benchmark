"""Independently reconstruct the December NeurIPS 2026 labels from archived public program columns."""

import argparse
from collections import Counter
import json
import re
from urllib.parse import urlsplit, parse_qs
from files import DATA, LOCAL, REPORT, checked, dump, file_hash, jsonl, read_rows
from editions import GRADES

BASE = REPORT / "formal/neurips-2026"
DATASET = DATA / "neurips-2026"
SECONDARY_SHA = "85c2e9b7f17544f79d2066e761f2d1b1d5302141544c677beba134f083b12f04"
FIELDS = ("id", "eventtype", "sourceurl", "paper_url", "decision", "virtualsite_url")
PROGRAM = "official-program-fields.jsonl.gz"
SECONDARY = "comparison-fields.jsonl.gz"


def capture(meta):
    p = LOCAL / "sources"
    raw = json.loads(checked(p / "neurips26.json", meta["program_sha256"]).read_bytes())
    other = json.loads(
        checked(p / "neurips26-crosscheck.json", SECONDARY_SHA).read_bytes()
    )
    if raw["next"] or raw["count"] != len(raw["results"]):
        raise ValueError("partial program")
    jsonl(BASE / PROGRAM, [{k: r.get(k) for k in FIELDS} for r in raw["results"]])
    jsonl(
        BASE / SECONDARY,
        [dict(id=r["id"], status=r["status"]) for r in other if r["track"] == "main"],
    )
    dump(
        BASE / "program-provenance.json",
        dict(
            program=meta["program"],
            raw_sha256=meta["program_sha256"],
            secondary=meta["crosscheck_source"],
            secondary_raw_sha256=SECONDARY_SHA,
            projection={n: file_hash(BASE / n) for n in [PROGRAM, SECONDARY]},
        ),
    )


def verify(meta):
    sources = json.loads((BASE / "program-provenance.json").read_bytes())
    if (sources["raw_sha256"], sources["secondary_raw_sha256"]) != (
        meta["program_sha256"],
        SECONDARY_SHA,
    ):
        raise ValueError("source mismatch")
    events = read_rows(checked(BASE / PROGRAM, sources["projection"][PROGRAM]))
    other = {
        r["id"]: r["status"]
        for r in read_rows(checked(BASE / SECONDARY, sources["projection"][SECONDARY]))
    }
    merged = {}
    seen = Counter()
    for e in events:
        if (
            e["eventtype"] != "Poster"
            or e["sourceurl"]
            != "https://openreview.net/group?id=NeurIPS.cc/2026/Conference"
        ):
            continue
        u = urlsplit(e["paper_url"])
        ids = parse_qs(u.query)["id"]
        if u.hostname != "openreview.net" or len(ids) != 1:
            raise ValueError("invalid program reference")
        k = ids[0]
        label = e["decision"]
        t = re.fullmatch(r"Accept \((poster|spotlight|oral)\)", label, re.I)[1].title()
        check = (
            "no archived match"
            if k not in other
            else "same tier"
            if t == other[k]
            else "different tier"
        )
        r = dict(
            id=k,
            label=label,
            rank=GRADES[t],
            source="https://neurips.cc" + e["virtualsite_url"],
            status="conflicting" if check == "different tier" else "included",
            crosscheck=check,
        )
        if k in merged and merged[k] != r:
            raise ValueError("conflicting repeated event")
        merged[k] = r
        seen[k] += 1
    actual = read_rows(
        checked(DATASET / "outcomes.jsonl.gz", meta["sha256"]["outcomes.jsonl.gz"])
    )
    if (
        sorted(merged.values(), key=lambda r: r["id"]) != actual
        or len(events) != meta["all_events"]
        or sum(n - 1 for n in seen.values()) != meta["duplicates"]
    ):
        raise ValueError("program view disagrees with sealed labels")
    print(
        "NeurIPS 2026:",
        len(events),
        "events;",
        len(actual),
        "distinct primary-track papers;",
        Counter(r["crosscheck"] for r in actual),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture", action="store_true")
    args = p.parse_args()
    m = json.loads((DATASET / "manifest.json").read_bytes())
    if args.capture:
        capture(m)
    verify(m)
