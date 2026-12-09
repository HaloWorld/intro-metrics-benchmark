"""Join published outcomes to the selected signed forecast, offline and after notification."""

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from evaluation import analyze
from expand2027 import EX, OLD_N, N
from files import dump, file_hash, jsonl, read_rows
from formal import DEADLINE, folder
from seal2027 import seal as verify_original
from seal2027_512 import seal as verify_expanded

EDITION = "iclr-2027"
BASE = folder(EDITION)
ACCEPT = {"accept", "oral", "spotlight", "poster"}
STATES = ACCEPT | {"reject", "withdrawn", "desk reject", "not public", "conflicting"}
PRESENT = {"poster": 0, "spotlight": 1, "oral": 2}


def date(s):
    ts = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if ts.tzinfo is None:
        raise ValueError("source timestamp must include timezone")
    return ts


def within_scope(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.hostname in {
        "iclr.cc",
        "www.iclr.cc",
        "openreview.net",
        "api2.openreview.net",
    }


def join(pred, labels, mode, humans=None):
    ranks = (
        PRESENT if mode == "presentation" else dict.fromkeys(ACCEPT, 1) | {"reject": 0}
    )
    rows = []
    unresolved = []
    for r in pred:
        evidence = labels.get(r["id"])
        label = evidence["label"] if evidence else "not public"
        if label not in ranks:
            unresolved.append(dict(id=r["id"], label=label))
            continue
        rating = humans.get(r["id"], []) if humans is not None else []
        rows.append(
            dict(
                **r,
                grade=ranks[label],
                label=label,
                status="included",
                human=sum(rating) / len(rating) if rating else None,
                outcome_source=evidence["source"],
            )
        )
    result, _ = analyze(rows, EDITION + "-" + mode, include_human=humans is not None)
    result.update(
        registered=len(pred),
        officially_resolved=len(rows),
        excluded_counts=dict(Counter(r["label"] for r in unresolved)),
        missing_or_outside=unresolved,
        missing_bounds_scope="Only officially adjudicated labels in this task. Unpublished IDs cannot be assigned to a tier.",
    )
    return rows, result


def run(path, early=None, size=N):
    if datetime.now(timezone.utc) < DEADLINE:
        raise ValueError("outcome gate closed before planned notification")
    if size == N:
        verify_expanded()
        base = EX
    elif size == OLD_N:
        verify_original()
        base = BASE
    else:
        raise ValueError("unregistered forecast size")
    signed = date(json.loads((base / "timestamp.json").read_bytes())["signed_at"])
    pred = read_rows(base / "predictions.jsonl.gz")
    allowed = {r["id"] for r in pred}
    labels = {}
    for r in read_rows(path):
        if (
            set(r) != {"id", "label", "source", "published_at"}
            or r["label"] not in STATES
            or not within_scope(r["source"])
        ):
            raise ValueError("expected a label-only official decision/program record")
        if r["id"] in labels or r["id"] not in allowed:
            raise ValueError("duplicate or unregistered public label")
        if not signed < date(r["published_at"]) <= datetime.now(timezone.utc):
            raise ValueError("official publication time is not after independent seal")
        labels[r["id"]] = r
    if not any(r["label"] in ACCEPT | {"reject"} for r in labels.values()):
        raise ValueError("no official decisions on registered IDs")
    human = None
    if early:
        human = {}
        for r in read_rows(early):
            if (
                set(r) != {"id", "ratings", "snapshot_at", "source"}
                or r["id"] not in allowed
                or r["id"] in human
            ):
                raise ValueError("unexpected or duplicate human anchor")
            if (
                urlsplit(r["source"]).scheme != "https"
                or date(r["snapshot_at"]) >= DEADLINE
                or not r["ratings"]
                or not all(
                    type(x) in (int, float) and 0 < x <= 10 for x in r["ratings"]
                )
            ):
                raise ValueError("early numeric snapshot unverified")
            human[r["id"]] = r["ratings"]
    out = (
        base
        / "after-release"
        / (file_hash(path)[:16] + ("-" + file_hash(early)[:12] if early else ""))
    )
    jsonl(out / "official.jsonl.gz", list(labels.values()))
    if early:
        jsonl(out / "early-score-vectors.jsonl.gz", read_rows(early))
    for mode in ("acceptance", "presentation"):
        rows, summary = join(pred, labels, mode, human)
        jsonl(out / (mode + "-papers.jsonl.gz"), rows)
        dump(out / (mode + ".json"), summary)
        print(
            mode,
            summary["officially_resolved"],
            summary["panels"]["models"].get("scores"),
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("official", type=Path)
    ap.add_argument("--early-numbers", type=Path)
    ap.add_argument("--positions", type=int, choices=[OLD_N, N], default=N)
    a = ap.parse_args()
    run(a.official, a.early_numbers, a.positions)
