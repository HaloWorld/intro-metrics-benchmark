"""The versioned V1 scoring instructions and acceptance rules."""

import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator

STANDARD = Path(__file__).with_name("standards") / "v1"
RUBRIC = STANDARD / "rubric.md"
_scoring = json.loads((STANDARD / "scoring.json").read_bytes())
SAFE = _scoring["evidence_scope"]
SCORER = _scoring["scorer"]
SCORE_SCHEMA = _scoring["score_schema"]
ITEM = SCORE_SCHEMA["properties"]["judgments"]["properties"]["advance"]
_validator = Draft202012Validator(SCORE_SCHEMA)


def accepts(text, answer):
    """Apply the frozen format, verbatim quotation, scope/result and half-grade gates."""
    if not _validator.is_valid(answer) or answer["recognized"] or answer["unusable"]:
        return False
    if not answer["main_claim_zh"].strip() or list(answer).index(
        "reservations_zh"
    ) > list(answer).index("judgments"):
        return False
    for dim, item in answer["judgments"].items():
        if (
            not answer["reservations_zh"][dim].strip()
            or not item["reason_zh"].strip()
            or tuple(item) != tuple(ITEM["properties"])
        ):
            return False
        for quote in item["quotes"]:
            start = text.find(quote)
            if not quote.strip() or start < 0 or text.find(quote, start + 1) >= 0:
                return False
        note = item["half_step_zh"].strip()
        sentences = [s for s in re.split(r"[。！？!?]+", note) if s.strip(' ”’"')]
        if int(2 * item["level"]) % 2:
            if len(sentences) != 1:
                return False
        elif note:
            return False
    support = answer["judgments"]["support"]
    roles = answer["support_roles"]
    return bool(roles["scope"] and (roles["results"] or support["level"] < 2)) and all(
        len(v) == len(set(v)) and all(1 <= i <= len(support["quotes"]) for i in v)
        for v in roles.values()
    )
