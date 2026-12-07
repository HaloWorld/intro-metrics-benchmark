"""Historical fixed draw for the last pilot; both prior cohorts and reserves are excluded."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from files import REPORT, checked, digest, file_hash, read_rows

OUT = REPORT / "historical_pilot3"
PREVIOUS = (REPORT / "historical_pilot", REPORT / "historical_pilot2")
SALT = "review-criteria-final-half-grade-pilot-v3|"
PER_TIER = 8


def frame():
    second = PREVIOUS[1]
    lock = json.loads((second / "lock.json").read_bytes())
    source = checked(second / "frame.jsonl.gz", lock["files"]["frame.jsonl.gz"])
    exclude = {
        r["id"] for cohort in PREVIOUS for r in read_rows(cohort / "inputs.jsonl.gz")
    }
    rows = [r for r in read_rows(source) if r["id"] not in exclude]
    return sorted(rows, key=lambda r: digest((SALT + r["id"]).encode()))


def draw_to(dest):
    from pilot2_sources import draw_from_frame

    draw_from_frame(frame(), dest, PER_TIER, SALT, "pilot3-blind|")


def verify_draw(rows):
    candidates = frame()
    selection = json.loads((OUT / "selection.json").read_bytes())
    previous_tiers = json.loads((PREVIOUS[1] / "selection.json").read_bytes())["strata"]
    if selection["selection_salt"] != SALT or set(selection["strata"]) != set(
        previous_tiers
    ):
        raise ValueError("wrong historical draw")
    chosen = set()
    for tier, attempts in selection["strata"].items():
        queue = [r["id"] for r in candidates if r["stratum"] == tier]
        included = [k for k, s in attempts if s == "included"]
        if (
            [k for k, _ in attempts] != queue[: len(attempts)]
            or len(included) != PER_TIER
            or attempts[-1][1] != "included"
        ):
            raise ValueError("unexpected selection or replacement")
        chosen.update(included)
    if [r["id"] for r in rows] != [r["id"] for r in candidates if r["id"] in chosen]:
        raise ValueError("changed sample order")
    return len(candidates)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["draw", "verify-sources"])
    if ap.parse_args().action == "draw":
        if (OUT / "lock.json").exists():
            raise SystemExit("registration exists; use verify-sources")
        draw_to(OUT)
    else:
        with TemporaryDirectory() as td:
            dest = Path(td)
            draw_to(dest)
            for name in ("selection.json", "inputs.jsonl.gz"):
                checked(dest / name, file_hash(OUT / name))
        print("verified the source draw and all historical input bytes")
