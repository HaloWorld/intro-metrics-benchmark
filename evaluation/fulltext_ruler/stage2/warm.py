"""Fetch only official version identifiers already returned by a completed per-paper ranking."""

import sys
import time
from .common import DATES, OLD, OUT, deps, papers, read, save
from .priors import official_atoms, recall_ids


def warm(edition):
    if edition not in DATES:
        raise ValueError("unregistered edition")
    roster = {p["blind_id"] for p in papers() if p["edition"] == edition}
    family = read(OLD / "private/earliest.json")
    attempted = set()
    history = []
    start = time.monotonic()
    while True:
        ranks = {}
        for k in roster:
            path = OUT / "index/ranks" / (k + ".json")
            if path.exists():
                ranks[k] = read(path)["top30"]
        missing = recall_ids(ranks, family) - attempted
        if missing and (len(missing) >= 130 or ranks.keys() == roster):
            cat, errors = official_atoms(missing, True)
            history.append(
                {
                    "completed_rankings": len(ranks),
                    "requested": len(missing),
                    "verified": len(cat),
                    "failures": errors,
                }
            )
            attempted.update(missing)
            save("public/warm-" + edition + ".json", history)
            print(edition, "ranked", len(ranks), "versions", len(cat), "/", len(missing), flush=True)
        if ranks.keys() == roster:
            return
        if time.monotonic() - start > 3600:
            raise TimeoutError("per-paper ranking did not finish")
        time.sleep(8)


if __name__ == "__main__":
    deps()
    warm(sys.argv[1])
