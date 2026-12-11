"""Prespecified readouts and exact versus normalized, within-block quotation checks."""

from collections import Counter
from functools import lru_cache
from statistics import mean
import unicodedata
from ..stage1 import evaluation as base, protocol as original
from . import review_metrics as metrics

WEIGHTS = (2, 1.5, 0.5, 1, 1, 1.5, 1)
COMPARATORS = {"none": 0, "minor": 1, "major": 2, "uncertain": 1}
RAW_METHODS = ("equal", "equal_minus_comp", "value_weighted_comp", "direct")
RIDGES = {
    f"{method}_a{alpha}": (risks, alpha)
    for method, risks in (("oof_ridge", False), ("oof_ridge_plus_risks", True))
    for alpha in (1, 20)
}
METHODS = (*RAW_METHODS, *RIDGES)
MODES = ("raw", "ligatures", "whitespace", "nfkc", "ligatures_whitespace", "nfkc_whitespace")
LIGATURES = str.maketrans(
    {chr(i): unicodedata.normalize("NFKC", chr(i)) for i in range(0xFB00, 0xFB07)}
)


def transparent(record):
    x = metrics.features(record)
    penalty = 0.3 * COMPARATORS[record["risks"]["comparators_cost"]["level"]]
    equal = mean(x)
    return {
        "equal": equal,
        "equal_minus_comp": equal - penalty,
        "value_weighted_comp": sum(w * v for w, v in zip(WEIGHTS, x)) / 8.5 - penalty,
        "direct": record["overall"],
    }


def score_maps(group, records):
    keys = {p["blind_id"] for p in group}
    maps = {
        r: {k: transparent(z) for k, z in values.items() if k in keys} for r, values in records.items()
    }
    folds = {}
    for name, (risks, alpha) in RIDGES.items():
        feat = {r: {k: metrics.features(records[r][k], risks) for k in maps[r]} for r in maps}
        a, b, folds[name] = base.oof(group, feat["r1"], feat["r2"], alpha=alpha)
        for rep, m in (("r1", a), ("r2", b)):
            for k, v in m.items():
                maps[rep][k][name] = v
    return maps, folds


def normalize(s, mode):
    if "ligatures" in mode:
        s = s.translate(LIGATURES)
    if "nfkc" in mode:
        s = unicodedata.normalize("NFKC", s)
    return " ".join(s.split()) if "whitespace" in mode else s


def audit(packet, diag):
    blocks = {b["id"]: b["text"] for b in packet["blocks"]}
    regions = original.sections(packet["blocks"])

    @lru_cache(None)
    def forms(bid, mode):
        s = blocks[bid]
        return normalize(s, mode), [
            normalize(s[a:b], mode) for tag, a, b in regions.get(bid, []) if tag in ("main", "appendix")
        ]

    rows = []
    for q in diag["quotes"]:
        bid = q["block_id"]
        flags = {"raw": q["block_exact"]}
        strict = {"raw": q["strict"]}
        for mode in MODES[1:]:
            needle = normalize(q["quote"], mode)
            text, sections = forms(bid, mode) if bid in blocks else ("", [])
            flags[mode] = bool(needle.strip()) and original.one_occurrence(text, needle)
            strict[mode] = flags[mode] and any(needle in s for s in sections)
        rows.append(
            {
                "field": q["field"],
                "block_id": bid,
                "raw_location": q["location"],
                "exact": flags,
                "strict": strict,
            }
        )
    return {
        "quotes": rows,
        "all_block_exact": {m: all(x["exact"][m] for x in rows) for m in MODES},
        "strict_paper": {m: all(x["strict"][m] for x in rows) for m in MODES},
    }


def audit_summary(items):
    rows = [q for v in items for q in v["quotes"]]
    modes = {
        m: {
            "exact": sum(q["exact"][m] for q in rows),
            "strict_papers": sum(x["strict_paper"][m] for x in items),
            "all_block_exact_papers": sum(x["all_block_exact"][m] for x in items),
        }
        for m in MODES
    }
    recoveries = Counter()
    for q in rows:
        x = q["exact"]
        if x["raw"] and not x["nfkc_whitespace"]:
            recoveries["lost_uniqueness"] += 1
        if not x["raw"] and x["nfkc_whitespace"]:
            if x["whitespace"]:
                reason = "whitespace_suffices"
            elif x["ligatures"]:
                reason = "ligatures_alone"
            elif x["ligatures_whitespace"]:
                reason = "ligatures_and_whitespace"
            else:
                reason = "other_nfkc_required"
            recoveries[reason] += 1
    failed = [x for x in items if not x["strict_paper"]["raw"]]
    rescued = [x["strict_paper"] for x in failed if x["strict_paper"]["nfkc_whitespace"]]
    return {
        "papers": len(items),
        "quotes": len(rows),
        "modes": modes,
        "recovery": dict(recoveries),
        "paper_attribution": {
            "raw_failures": len(failed),
            "rescued_by_nfkc_whitespace": len(rescued),
            "whitespace_suffices": sum(x["whitespace"] for x in rescued),
            "ligature_needed_and_sufficient_with_whitespace": sum(
                x["ligatures_whitespace"] and not x["whitespace"] for x in rescued
            ),
            "needs_other_nfkc": sum(
                not x["ligatures_whitespace"] and not x["whitespace"] for x in rescued
            ),
            "normalized_all_exact_but_outside_body_or_appendix": sum(
                x["all_block_exact"]["nfkc_whitespace"] and not x["strict_paper"]["nfkc_whitespace"]
                for x in items
            ),
            "normalized_still_has_block_miss": sum(
                not x["all_block_exact"]["nfkc_whitespace"] for x in items
            ),
            "raw_pass_lost_after_normalization": sum(
                x["strict_paper"]["raw"] and not x["strict_paper"]["nfkc_whitespace"] for x in items
            ),
        },
        "raw_locations": dict(Counter(q["raw_location"] for q in rows)),
        "normalized_fraction_of_raw_quote_failures_recovered": sum(
            not q["exact"]["raw"] and q["exact"]["nfkc_whitespace"] for q in rows
        )
        / (len(rows) - modes["raw"]["exact"])
        if len(rows) > modes["raw"]["exact"]
        else None,
    }
