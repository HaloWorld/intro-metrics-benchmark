"""Verify schema, metadata, file fingerprints and the boundaries between reader and evaluator tables."""

import argparse
from collections import Counter
import json
from jsonschema import Draft202012Validator
from files import DATA, ROOT, blind_id, checked, digest, norm, order, read_rows

KINDS = {
    "roster": "roster",
    "inputs": "input",
    "outcomes": "outcome",
    "early_scores": "early",
}


def verify(edition):
    base = DATA / edition
    meta = json.loads((base / "manifest.json").read_bytes())
    schema = json.loads((ROOT / "schema/peer_edition.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    tables = {}
    for name, kind in KINDS.items():
        file = name + ".jsonl.gz"
        rs = read_rows(checked(base / file, meta["sha256"][file]))
        if len(rs) != meta["counts"][file]:
            raise ValueError("count differs")
        validator = Draft202012Validator(schema["$defs"][kind])
        for r in rs:
            validator.validate(r)
        tables[name] = rs
    roster = tables["roster"]
    ids = {r["id"] for r in roster}
    if len(ids) != len(roster):
        raise ValueError("duplicate roster key")
    expected = {r["blind_id"]: r for r in roster if r["status"] == "ready"}
    ins = tables["inputs"]
    if set(expected) != {r["blind_id"] for r in ins} or len(expected) != len(ins):
        raise ValueError("missing input or duplicate")
    if any(
        blind_id(meta["edition"], r["id"]) != r["blind_id"]
        or r["work_id"] != "openreview:" + r["id"]
        for r in roster
    ):
        raise ValueError("invalid identity link")
    for r in ins:
        src = expected[r["blind_id"]]
        if (
            set(r) != {"blind_id", "content_sha256", "introduction"}
            or r["content_sha256"] != digest(r["introduction"].encode())
            or r["content_sha256"] != src["content_sha256"]
        ):
            raise ValueError("input mismatch")
        if (
            src["id"] in r["introduction"]
            or src["doc_id"] != src["work_id"] + "@" + src["version_sha256"]
        ):
            raise ValueError("unmasked identifier or ambiguous source version")
    for name in ("early_scores", "outcomes"):
        keys = [r["id"] for r in tables[name]]
        if len(set(keys)) != len(keys) or set(keys) - ids:
            raise ValueError("duplicate or unregistered evaluator rows")
    for r in tables["early_scores"]:
        if (r["status"] == "observed") != bool(r["ratings"]) or any(
            not 0 < x <= 10 for x in r["ratings"]
        ):
            raise ValueError("invalid early rating")
    if edition == "iclr-2027":
        if (
            len(roster) != 2048
            or tables["early_scores"]
            or tables["outcomes"]
            or [r["id"] for r in roster]
            != sorted(ids, key=lambda k: order(meta["edition"], k))
        ):
            raise ValueError("prospective roster order or isolation changed")
        for r in expected.values():
            if norm(r["locator"]["clean_end"][1]).removeprefix("2") not in norm(
                r["locator"]["raw_end"][1]
            ):
                raise ValueError("unmatched section boundary")
    print(
        edition,
        {k: len(v) for k, v in tables.items()},
        Counter(r["status"] for r in roster),
    )
    return {r["content_sha256"] for r in ins}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("editions", nargs="*")
    editions = p.parse_args().editions or sorted(
        f.parent.name for f in DATA.glob("*/manifest.json")
    )
    seen = set()
    for edition in editions:
        sigs = verify(edition)
        print("identical introductions across earlier editions:", len(sigs & seen))
        seen.update(sigs)
