"""Version 0.1. Count directional comparator phrases followed by a generic object."""

import re


DIRECTION = re.compile(
    r"\b(?:outperform(?:s|ed|ing)?|surpass(?:es|ed|ing)?|better\s+than|"
    r"(?:improv(?:e[ds]?|ing)|improvements?)\s+(?:on|upon|over))\b",
    re.IGNORECASE,
)
STATE_OF_ART = r"(?:state[- ]of[- ]the[- ]art|sota)"
MODIFIER = (
    rf"(?:the|all|most|other|current|existing|previous|prior|earlier|recent|best|"
    rf"competing|conventional|standard|leading|representative|baseline|{STATE_OF_ART})"
)
CLASS = r"(?:methods?|techniques?|algorithms?|approaches|approach|systems?|models?|baselines?|studies|work[s]?|results?)"
GENERIC = re.compile(
    rf"\s+(?:(?:the\s+)?(?:performance|capabilit(?:y|ies))\s+of\s+)?"
    rf"(?:(?:{MODIFIER}\s+)+{CLASS}\b|baselines?\b|(?:the\s+)?{STATE_OF_ART}\b(?![- ]+[A-Za-z]))",
    re.IGNORECASE,
)
ATTACHED = re.compile(
    r"\s*(?:\[\s*\d[\d,; –—-]*\]|\([^()]{0,100}\b(?:19|20)\d{2}[a-z]?\b[^()]{0,25}\)"
    r"|,?\s*(?:such as|including)\s+[A-Za-z0-9])",
    re.IGNORECASE,
)


def comparisons(text):
    """Use offsets into the caller's normalized text. Yield one record per directional phrase."""
    for direction in DIRECTION.finditer(text):
        obj = GENERIC.match(text, direction.end())
        status = "other_object"
        end = direction.end()
        if obj:
            end = obj.end()
            status = "attached_reference" if ATTACHED.match(text, end) else "generic_alert"
        yield {
            "start": direction.start(), "end": end, "text": text[direction.start():end],
            "direction": direction.group(), "status": status,
        }
