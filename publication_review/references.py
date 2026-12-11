"""Measured comparison profiles and the integer anchors of the published rubric."""

import json
import math
import re

from .model import INTRO
from .rubric import RUBRIC, STANDARD

PROFILE_PATH = STANDARD / "reference_profiles.json"


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def read_profiles(path=None):
    data = json.loads((path or PROFILE_PATH).read_text(encoding="utf-8"))
    if data["dimension_order"] != list(INTRO):
        raise ValueError("Reference dimension order changed")
    profiles = data["profiles"]
    ids = set()
    for p in profiles:
        key = p["id"]
        if (
            not re.fullmatch(r"[a-zA-Z][\w-]*", key, re.ASCII)
            or key in ids
            or not re.fullmatch(r"#[0-9A-Fa-f]{6}", p["color"])
            or not re.fullmatch(r"(?:none|\d+(?:[ ,]+\d+)*|)", p["dash"])
            or type(p["n"]) is not int
            or p["n"] < 1
            or len(p["dims"]) != 4
            or not all(finite_number(x) and 0 <= x <= 4 for x in p["dims"])
            or not finite_number(p["total_mean"])
            or abs(p["total_mean"] - sum(p["dims"])) > 0.021
            or not all(
                isinstance(p[k], str) and p[k].strip()
                for k in ("model", "label", "source_note")
            )
            or type(p["default_on"]) is not bool
        ):
            raise ValueError("Invalid comparison profile: " + key)
        ids.add(key)
        if key == "accepted" or "total_histogram" in p:
            h = p["total_histogram"]
            if (
                len(h) != 33
                or any(type(n) is not int or n < 0 for n in h)
                or sum(h) != p["n"]
                or abs(
                    sum(i * n / 2 for i, n in enumerate(h)) / p["n"] - p["total_mean"]
                )
                > 0.006
            ):
                raise ValueError("Invalid empirical total distribution: " + key)
    if not {"accepted", "rejected"}.issubset(ids):
        raise ValueError("Missing historical comparison profiles")
    return profiles


def standing(total, accepted):
    hist = accepted["total_histogram"]
    lower = sum(n for tick, n in enumerate(hist) if tick < total * 2)
    ties = sum(n for tick, n in enumerate(hist) if tick == total * 2)
    return lower, ties, sum(hist)


def rubric_cells():
    rows = []
    for line in RUBRIC.read_text(encoding="utf-8").splitlines():
        if re.match(r"^\| \*\*[0-4]\*\* \|", line):
            cells = [c.strip().replace("**", "") for c in line.strip("|").split("|")]
            if cells[0] != str(len(rows)) or len(cells) != 5:
                raise ValueError("Changed public rubric table")
            rows.append(cells[1:])
    if len(rows) != 5:
        raise ValueError("Missing public rubric levels")
    return rows
