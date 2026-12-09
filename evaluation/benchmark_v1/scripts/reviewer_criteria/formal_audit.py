"""Independent claim-scope diagnostic after all formal ICLR 2026 predictions are fixed."""

import argparse
from collections import Counter
import json
from files import LOCAL, dump
from formal import EVIDENCE_SCOPE, folder, inputs, records
from pilot2 import checked_records, check_verdicts, run_packets
from pilot3 import SCOPE_SCHEMA, assess_scope, packets_for, request

EDITION = "iclr-2026"


def audit(run=False):
    f = folder(EDITION)
    selected = json.loads((f / "results.json").read_bytes())["scope_sample"]
    all_inputs = inputs(EDITION)
    by = {r["blind_id"]: r for r in all_inputs}
    reads = records(EDITION, "structured", all_inputs)
    if set(reads) != set(by):
        raise ValueError("first readings incomplete")
    packets = packets_for(
        "scope", [by[k] for k in selected], {k: reads[k] for k in selected}
    )

    def prompt(p):
        return EVIDENCE_SCOPE + request("scope", p)

    dest = f / "scope_readings.jsonl.gz"
    raw = checked_records(dest, packets, prompt, SCOPE_SCHEMA)
    if run and len(raw) != len(packets):
        run_packets(
            packets,
            raw,
            name="formal-scope-diagnostic-iclr-2026-v1",
            prompt_for=prompt,
            schema=SCOPE_SCHEMA,
            cache_dir=LOCAL / "formal",
            output=dest,
            check_response=check_verdicts,
        )
        raw = checked_records(dest, packets, prompt, SCOPE_SCHEMA)
    if len(raw) != len(packets):
        raise ValueError("scope diagnostic incomplete")
    out = []
    for p in packets:
        response = raw[p["blind_id"]]["response"]
        check_verdicts(p, response)
        for k, item, ans in zip(
            p["members"], p["items"], response["checks"], strict=True
        ):
            out.append(dict(blind_id=k, **assess_scope(item, ans)))
    if len(out) != len(selected):
        raise ValueError("diagnostic cohort changed")
    dump(
        f / "scope_audit.json",
        dict(
            n=len(out),
            counts=dict(Counter(r["effective_verdict"] for r in out)),
            rows=out,
        ),
    )
    print("scope", len(out), Counter(r["effective_verdict"] for r in out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", action="store_true")
    audit(ap.parse_args().run)
