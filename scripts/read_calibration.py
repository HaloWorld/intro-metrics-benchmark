"""Read calibration prose with PDF page and line locators, without computing a metric."""

import argparse
import re

from corpus import extract, json_file, sections


# Deliberately wider than the candidate grammar to find claims it missed.
CUES = re.compile(
    r"superior|better|faster|stronger|higher|improv|state[- ]of[- ]the[- ]art|outperform|"
    r"competitive|compared|relative to|achiev|large margin|gain|versus|benchmark|our results",
    re.IGNORECASE,
)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="default: all 30 calibration papers")
    parser.add_argument("--cues", action="store_true", help="show cues, their neighbors, and closing lines")
    args = parser.parse_args()
    spans = sections()
    if set(args.ids) - set(spans):
        parser.error("Only calibration IDs are available in this round")
    archive = json_file("data/recovery.json")["text_archive"]["papers"]
    for paper in json_file("data/papers.json"):
        pid = paper["id"]
        if pid not in spans or (args.ids and pid not in args.ids):
            continue
        passage = extract(paper, spans[pid], archive)
        stops = passage.offsets[1:] + [len(passage.text)]
        lines = [passage.text[a:b].strip() for a, b in zip(passage.offsets, stops)]
        selected = set(range(len(lines)))
        if args.cues:
            selected = set(range(max(0, len(lines) - 8), len(lines)))
            for index, line in enumerate(lines):
                if CUES.search(line):
                    selected.update(range(max(0, index - 1), min(len(lines), index + 2)))
        print(f"\n{pid}  {paper['title']}")
        for index in sorted(selected):
            page, line = passage.locations[index]
            print(f"  p{page}:L{line}  {lines[index]}")
