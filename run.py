"""Replay round 01 offline against the fixed calibration texts (Python 3.9+)."""

import argparse
from collections import Counter
from bisect import bisect_right
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from metrics.comparator import comparisons
from scripts.corpus import ROOT, extract, join_lines, json_file, sections, sha


ROUND = ROOT / "rounds/01"
RESULT = ROUND / "results.json"
STOPS = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(“‘\"•❶-❿])|\s+(?=[•❶-❿])")
ABBREVIATION = re.compile(r"(?:\bet al|\b[A-Z]|\b(?:Fig|Figs|Eq|Sec|Sect|Tab|Theor|alg)|e\.g|i\.e)\.$")


def annotated_matches(passage):
    text = passage.text
    boundaries = [0]
    for sep in STOPS.finditer(text):
        if not ABBREVIATION.search(text[max(0, sep.start() - 12):sep.start()]):
            boundaries.append(sep.end())
    boundaries.append(len(text))
    matches = []
    for match in comparisons(text):
        start, end = match["start"], match["end"]
        ix = bisect_right(boundaries, start) - 1
        sentence = text[boundaries[ix]:boundaries[ix + 1]].strip()
        matches.append({
            **match, "location": passage.location(start, end),
            "sentence": sentence,
        })
    return matches


def read_corpus():
    records = [p for p in json_file("data/papers.json") if p["group"] == "校准"]
    bounds = sections()
    archive = json_file("data/recovery.json")["text_archive"]["papers"]
    if len(records) != 30 or set(bounds) != {p["id"] for p in records}:
        raise ValueError("calibration cohort and extraction spans disagree")
    papers, passages = [], {}
    for record in records:
        pid = record["id"]
        row = {"id": pid, "material": "paper_original", "source": bounds[pid]["format"]}
        try:
            passage = extract(record, bounds[pid], archive)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            papers.append({**row, "status": "missing", "reason": str(exc), "alerts": None})
            continue
        passages[pid] = passage
        hits = annotated_matches(passage)
        papers.append({
            **row, "status": "readable", "prose_sha256": sha(passage.text.encode("utf-8")),
            "prose_words": len(passage.text.split()), "frames": len(hits),
            "alerts": sum(h["status"] == "generic_alert" for h in hits), "matches": hits,
        })
    return papers, passages


def n_alerts(text):
    return sum(item["status"] == "generic_alert" for item in comparisons(text))


def controlled_edits(passages):
    spec = json_file("rounds/01/controls.json")
    results = []
    for edit in spec["edits"]:
        pid = edit["source"]
        seed = spec["anchors"][pid]
        row = {"id": edit["id"], "material": "constructed_edit", "source": pid, "expected": edit["ideal"]}
        if pid not in passages:
            results.append({**row, "status": "missing_source"})
            continue
        passage = passages[pid]
        if passage.text.count(seed) != 1 or seed.count(edit["old"]) != 1:
            raise ValueError(f"ambiguous or changed original for {edit['id']}")
        start = passage.text.index(seed)
        variant = seed.replace(edit["old"], edit["new"])
        variant = join_lines((1, i, s) for i, s in enumerate(variant.splitlines(), 1)).text
        count = n_alerts(variant)
        results.append({
            **row, "source_location": passage.location(start, start + len(seed)),
            "original_count": n_alerts(seed), "edited_text": variant,
            "observed": count, "status": "as_expected" if count == edit["ideal"] else "failed_expectation",
        })
    return results


def regression_cases(passages, cases):
    results = []
    for case in cases:
        pid, quote = case["paper"], case["quote"]
        row = {"id": case["id"], "paper": pid, "material": "paper_original",
               "review": case["review"], "should_prompt": case["should_prompt"]}
        if pid not in passages:
            results.append({**row, "status": "missing_source"})
            continue
        passage = passages[pid]
        if passage.text.count(quote) != 1:
            raise ValueError(f"regression quote not unique or missing: {case['id']}")
        start = passage.text.index(quote)
        end = start + len(quote)
        # Use the full introduction: an attached reference can lie outside the quote.
        count = sum(h["status"] == "generic_alert" and start <= h["start"] < end
                    for h in comparisons(passage.text))
        comparison = case["should_prompt"]
        context_location = None
        if case.get("context"):
            evidence = case["context"]
            if passage.text.count(evidence) != 1:
                raise ValueError(f"missing or ambiguous context for {case['id']}")
            offset = passage.text.index(evidence)
            context_location = passage.location(offset, offset + len(evidence))
        results.append({
            **row, "location": passage.location(start, end), "observed_alerts": count,
            "context_location": context_location,
            "agrees_with_reading": bool(count) == comparison if comparison is not None else None,
            "status": "checked",
        })
    return results


def run():
    papers, passages = read_corpus()
    available = [p for p in papers if p["status"] == "readable"]
    controls = controlled_edits(passages)
    cases = json_file("rounds/01/regressions.json")
    regressions = regression_cases(passages, cases)
    checked = [r for r in regressions if r["status"] == "checked"]
    review = {
        "alert_cases_by_round01_reading": dict(Counter(r["review"] for r in checked if r["observed_alerts"])),
        "recorded_misses_still_silent": sum(r["review"] == "missed_alert" and not r["observed_alerts"]
                                            for r in checked),
    }
    return {
        "round": "01", "metric": "generic comparator v0.1", "cohort": "校准",
        "counts": {
            "registered": len(papers), "readable": len(available), "missing": len(papers) - len(available),
            "papers_with_frames": sum(p["frames"] > 0 for p in available),
            "papers_without_frames": sum(p["frames"] == 0 for p in available),
            "papers_with_alerts": sum(p["alerts"] > 0 for p in available),
            "frames": sum(p["frames"] for p in available), "alerts": sum(p["alerts"] for p in available),
            "constructed_edits": len(controls), "historical_revisions_evaluated": 0,
        },
        "papers": papers, "controls": controls, "regressions": regressions, "case_review": review,
    }


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        temp.write(text)
    os.replace(temp.name, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="also save the complete result at this path")
    args = parser.parse_args()
    result = run()
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(json.dumps(result["counts"], ensure_ascii=False))
    print("Original passages:", result["case_review"])
    print("Constructed edits:", dict(Counter(c["status"] for c in result["controls"])))
    for paper in result["papers"]:
        if paper["status"] == "missing":
            print(f"{paper['id']} NA: {paper['reason']}", file=sys.stderr)
    if args.output:
        save(args.output, serialized)
    elif not RESULT.exists() or RESULT.read_text(encoding="utf-8") != serialized:
        sys.exit("Replay differs from the committed result. Use --output to inspect a separate copy.")
    else:
        print("Replay matches the committed result.")
