"""Offline integrity audit of the original answers, model settings, timestamps and absence of tool calls."""

import argparse
from collections import Counter
from datetime import datetime
import json
import re
from files import dump
from formal import EDITIONS, folder, inputs, line_names, records


def audit(edition):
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
    dump(folder(edition) / "transport_audit.json", out)
    print(edition, out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("edition", choices=EDITIONS)
    audit(p.parse_args().edition)
