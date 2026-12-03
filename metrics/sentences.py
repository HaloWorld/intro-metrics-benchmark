"""Sentence boundaries used for the frozen round-one comparator readings."""

import re


STOPS = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(“‘\"•❶-❿])|\s+(?=[•❶-❿])")
ABBREVIATION = re.compile(
    r"(?:\bet al|\b[A-Z]|\b(?:Fig|Figs|Eq|Sec|Sect|Tab|Theor|alg)|e\.g|i\.e)\.$"
)


def sentence_boundaries(text):
    return (
        [0]
        + [
            match.end()
            for match in STOPS.finditer(text)
            if not ABBREVIATION.search(text[max(0, match.start() - 12) : match.start()])
        ]
        + [len(text)]
    )
