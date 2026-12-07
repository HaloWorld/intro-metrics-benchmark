"""Offline integrity audit of the original answers, model settings, timestamps and absence of tool calls."""

import argparse
from collections import Counter
from datetime import datetime
import json
import re
from files import LOCAL, dump, jsonl, read_rows
from formal import EDITIONS, folder, inputs, line_names, records


def attempt_ledger(edition, capture=False):
    path = folder(edition) / "reader_attempts.jsonl.gz"
    prefix = "formal-half-v1-" + edition + "-"
    pending = capture and not path.exists()
    if pending:
        raw = []
        for name in sorted(
            (LOCAL / "formal" / "attempts").glob("*/" + prefix + "*.json")
        ):
            a = json.loads(name.read_bytes())
            raw.append(
                {
                    k: a.get(k)
                    for k in (
                        "paper",
                        "call",
                        "request_sha256",
                        "started_utc",
                        "status",
                        "model",
                        "effort",
                        "client_item_types",
                    )
                }
            )
        if not raw:
            raise ValueError("no local attempt receipts")
        attempts = raw
    else:
        attempts = read_rows(path)
    rows = inputs(edition)
    expected = {}
    for line in line_names(edition):
        ans = records(edition, line, rows)
        if len(rows) != len(ans):
            raise ValueError("original readings are incomplete")
        expected.update({(k, prefix + line): r["transport"] for k, r in ans.items()})
    completed = Counter()
    for a in attempts:
        key = (a["paper"], a["call"])
        tr = expected.get(key)
        if (
            tr is None
            or a["request_sha256"] != tr["request_sha256"]
            or a["model"] != tr["model"]
            or a["effort"] != tr["effort"]
        ):
            raise ValueError("unregistered attempt or changed request")
        if a["status"] == "completed":
            if (
                a["started_utc"] != tr["started_utc"]
                or a["client_item_types"] != tr["client_item_types"]
            ):
                raise ValueError("different completed reading")
            completed[key] += 1
        elif a["status"] != "failed":
            raise ValueError("unfinished attempt")
    if completed != Counter({k: 1 for k in expected}):
        raise ValueError("missing or multiple successful first readings")
    if pending:
        jsonl(path, attempts)
    return dict(Counter(a["status"] for a in attempts))


def audit(edition, capture=False):
    stages = attempt_ledger(edition, capture)
    rows = inputs(edition)
    by = {r["blind_id"] for r in rows}
    out = {}
    for line in line_names(edition):
        ans = records(edition, line, rows)
        if set(ans) != by:
            raise ValueError("incomplete original responses")
        events = Counter()
        start = []
        prints = set()
        for r in ans.values():
            tr = r["transport"]
            if (
                not re.fullmatch(r"[0-9a-f]{64}", tr["request_sha256"])
                or tr["request_sha256"] in prints
            ):
                raise ValueError("invalid or duplicate transport request hash")
            prints.add(tr["request_sha256"])
            if (
                not tr["client_item_types"]
                or "agent_message" not in tr["client_item_types"]
                or set(tr["client_item_types"])
                - {"agent_message", "reasoning", "plan_update"}
            ):
                raise ValueError("unapproved action in blind session")
            for s in tr["client_item_types"]:
                events[s] += 1
            if tr["usage"].get("output_tokens", 0) <= 0:
                raise ValueError("missing generation receipt")
            start.append(
                datetime.fromisoformat(tr["started_utc"].replace("Z", "+00:00"))
            )
        out[line] = dict(
            n=len(ans),
            events=dict(events),
            started_first=min(start).isoformat() if start else None,
            started_last=max(start).isoformat() if start else None,
        )
    if edition == "iclr-2027":
        signed = datetime.fromisoformat(
            json.loads((folder(edition) / "timestamp.json").read_bytes())["signed_at"]
        )
        if any(
            r["started_last"] and datetime.fromisoformat(r["started_last"]) >= signed
            for r in out.values()
        ):
            raise ValueError(
                "a prospective reading was started after the timestamp authority signed"
            )
    dump(folder(edition) / "transport_audit.json", dict(readers=out, attempts=stages))
    print(edition, out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("edition", choices=EDITIONS)
    p.add_argument("--capture-attempts", action="store_true")
    args = p.parse_args()
    audit(args.edition, args.capture_attempts)
