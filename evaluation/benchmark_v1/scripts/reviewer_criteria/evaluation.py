"""Offline paired, within-edition evaluation. Readers and sealed inputs never open this module."""

import argparse
import json
import sys
from collections import Counter
from itertools import combinations
from statistics import fmean

import numpy as np
from files import DATA, OLD, ROOT, checked, digest, dump, jsonl, read_rows
from formal import folder, inputs, judgment, line_names, records

sys.path.insert(0, str(ROOT / "scripts/peer_tier"))
from compare import statistic
from score import DRAWS, ci, named_rng

METHODS = ("structured", "direct", "human")
DELTAS = (("structured", "direct"), ("human", "structured"), ("human", "direct"))
SCOPE_SALT = "formal-v1-2026-scope-sample|"


def source(edition, table):
    root = DATA / edition
    name = table + ".jsonl.gz"
    meta = json.loads((root / "manifest.json").read_bytes())
    return read_rows(checked(root / name, meta["sha256"][name]))


def forecasts(edition):
    packets = inputs(edition)
    lock = json.loads((folder(edition) / "lock.json").read_bytes())
    by = {r["blind_id"]: r for r in packets}
    pred = {k: {} for k in lock["roster"]}
    for name in line_names(edition):
        raw = records(edition, name, packets)
        if set(raw) != set(by):
            raise ValueError(
                f"{edition} {name}: only {len(raw)} of {len(by)} responses sealed"
            )
        for key, ans in raw.items():
            pred[key][name] = judgment(name, by[key], ans["response"])
    roster = {r["blind_id"]: r for r in source(edition, "roster")}
    if edition == "iclr-2026":
        old = json.loads(
            checked(
                OLD / "margin_main_readings.json", lock["historical_direct_sha256"]
            ).read_bytes()
        )
        old_by = {r["id"]: r for r in old["rows"]}
        if len(old_by) != len(old["rows"]):
            raise ValueError("duplicate archived direct reading")
        for key in by:
            r = old_by.get(roster[key]["id"])
            if r is None:
                continue
            if r["input_sha256"] != by[key]["body_sha256"]:
                raise ValueError("archived direct reader used a different body")
            pred[key]["direct"] = dict(
                valid=r["valid"],
                score=r["peer_score"] if r["valid"] else None,
                recognized=r["recognized"],
                unusable=r["unusable"],
                quote_ok=r["grounded"],
            )
    out = []
    for key in lock["roster"]:
        r = roster[key]
        item = dict(
            id=r["id"],
            blind_id=key,
            content_sha256=r["content_sha256"],
            source_status=r["status"],
        )
        for name in ("structured", "direct"):
            a = pred[key].get(name)
            item[name] = a["score"] if a else None
            item[name + "_check"] = a
        out.append(item)
    return out


def labeled(edition, pred):
    labels = {r["id"]: r for r in source(edition, "outcomes")}
    humans = {r["id"]: r for r in source(edition, "early_scores")}
    if not labels:
        raise ValueError("no published outcomes")
    if set(labels) != {r["id"] for r in pred}:
        raise ValueError("outcome table and registered comparison cohort differ")
    rows = []
    for r in pred:
        t = labels[r["id"]]
        h = humans.get(r["id"], {}).get("ratings", [])
        rows.append(
            dict(
                **r,
                grade=t["rank"],
                label=t["label"],
                status=t["status"],
                human=fmean(h) if h else None,
            )
        )
    return rows


def panel(rows, names, edition, detail=False):
    grades = sorted({r["grade"] for r in rows if r["grade"] is not None})
    total = [sum(r["grade"] == g for r in rows) for g in grades]
    groups = [
        [
            r
            for r in rows
            if r["grade"] == g
            and r["status"] == "included"
            and all(r[k] is not None for k in names)
        ]
        for g in grades
    ]
    ns = list(map(len, groups))
    out = dict(
        methods=names,
        total=len(rows),
        n=sum(ns),
        by_grade={g: [n, t] for g, n, t in zip(grades, ns, total)},
        scores={},
        differences={},
        tier_pairs=[],
        pair_changes={},
    )
    contributions = {}
    if len(grades) < 2 or not all(ns):
        out["status"] = "insufficient common tier coverage"
        return out, contributions
    values = [np.array([[r[k] for k in names] for r in group]) for group in groups]
    points = statistic(values)
    rng = named_rng("formal-paired-v1|" + edition + "|" + ",".join(names))
    # Multinomial counts are identical in law to drawing whole papers with replacement.
    # The same columns of counts are applied to every method and every grade pair.
    weights = [
        rng.multinomial(n, np.full(n, 1 / n), size=DRAWS).astype(float) for n in ns
    ]
    pairs = list(combinations(range(len(grades)), 2))
    boot = np.zeros((DRAWS, len(names)))
    missing_bounds = np.zeros((len(names), 2))
    deltas = [(a, b) for a, b in DELTAS if a in names and b in names]
    paired_bounds = {a + "-" + b: np.zeros(2) for a, b in deltas}
    change_counts = {a + "-" + b: Counter() for a, b in deltas}
    paper_tallies = {r["id"]: np.zeros(len(names)) for group in groups for r in group}
    for lo, hi in pairs:
        low_values, high_values = values[lo], values[hi]
        psize = ns[lo] * ns[hi]
        frac = psize / (total[lo] * total[hi])
        matrices = {}
        bucket = dict(
            high=grades[hi],
            low=grades[lo],
            observed_pairs=psize,
            all_pairs=total[lo] * total[hi],
            scores={},
            differences={},
        )
        pb = np.zeros_like(boot)
        for j, k in enumerate(names):
            diff = high_values[:, None, j] - low_values[None, :, j]
            m = (diff > 0).astype(float) + 0.5 * (diff == 0)
            matrices[k] = m
            point = float(m.mean())
            for start in range(0, DRAWS, 256):
                sl = slice(start, start + 256)
                pb[sl, j] = ((weights[hi][sl] @ m) * weights[lo][sl]).sum(
                    axis=1
                ) / psize
            limits = np.array([point * frac, point * frac + 1 - frac])
            bucket["scores"][k] = dict(
                value=point,
                ci=ci(pb[:, j]),
                ties=int((diff == 0).sum()),
                wins=int((diff > 0).sum()),
                missing_bounds=limits.tolist(),
            )
            missing_bounds[j] += limits / len(pairs)
            if detail:
                for index, r in enumerate(groups[hi]):
                    paper_tallies[r["id"]][j] += m[index].mean() / (len(grades) - 1)
                for index, r in enumerate(groups[lo]):
                    paper_tallies[r["id"]][j] += m[:, index].mean() / (len(grades) - 1)
        for a, b in deltas:
            key = a + "-" + b
            v = matrices[a] - matrices[b]
            delta = float(v.mean())
            c = {str(level): int((v == level).sum()) for level in (-1, -0.5, 0, 0.5, 1)}
            change_counts[key].update(c)
            limits = np.array([delta * frac - (1 - frac), delta * frac + (1 - frac)])
            paired_bounds[key] += limits / len(pairs)
            bucket["differences"][key] = dict(
                value=delta,
                ci=ci(pb[:, names.index(a)] - pb[:, names.index(b)]),
                counts=c,
                missing_bounds=limits.tolist(),
            )
        out["tier_pairs"].append(bucket)
        boot += pb / len(pairs)
    for j, k in enumerate(names):
        out["scores"][k] = dict(
            value=float(points[j]),
            ci=ci(boot[:, j]),
            missing_bounds=missing_bounds[j].tolist(),
        )
        if not np.isclose(
            points[j], fmean(d["scores"][k]["value"] for d in out["tier_pairs"])
        ):
            raise ValueError("rank and pair statistics disagree")
    for a, b in deltas:
        key = a + "-" + b
        out["differences"][key] = dict(
            value=float(points[names.index(a)] - points[names.index(b)]),
            ci=ci(boot[:, names.index(a)] - boot[:, names.index(b)]),
            missing_bounds=paired_bounds[key].tolist(),
        )
        out["pair_changes"][key] = dict(change_counts[key])
    if detail:
        contributions = {
            key: dict(zip(names, map(float, v))) for key, v in paper_tallies.items()
        }
    return out, contributions


def analyze(rows, edition, include_human=True):
    names = METHODS if include_human else METHODS[:2]
    out = dict(draws=DRAWS, edition=edition, panels={}, coverage={})
    plans = {**{k: (k,) for k in names}, "models": METHODS[:2]}
    if include_human:
        plans["all_three"] = METHODS
        plans["human_structured"] = ("structured", "human")
    cases = {}
    for plan, methods in plans.items():
        result, cs = panel(rows, methods, edition, detail=plan == "all_three")
        out["panels"][plan] = result
        if cs:
            cases = cs
    for k in names[:2]:
        checks = [r.get(k + "_check") for r in rows]
        out["coverage"][k] = dict(
            positions=len(rows),
            responses=sum(a is not None for a in checks),
            valid=sum(r[k] is not None for r in rows),
            recognized=sum(bool(a and a["recognized"]) for a in checks),
            unusable=sum(bool(a and a["unusable"]) for a in checks),
            quote_failed=sum(bool(a and not a["quote_ok"]) for a in checks),
            format_failed=sum(bool(a and not a.get("format_ok", True)) for a in checks),
        )
    return out, cases


def chosen(rows, cs):
    choices = []
    used = set()
    for a, b in (
        ("structured", "direct"),
        ("direct", "structured"),
        ("human", "structured"),
    ):
        for grade in sorted({r["grade"] for r in rows if r["id"] in cs}):
            candidates = [
                r
                for r in rows
                if r["id"] in cs
                and r["grade"] == grade
                and r["id"] not in used
                and cs[r["id"]][a] > cs[r["id"]][b]
            ]
            if not candidates:
                continue
            r = min(
                candidates,
                key=lambda r: (-(cs[r["id"]][a] - cs[r["id"]][b]), r["blind_id"]),
            )
            used.add(r["id"])
            choices.append(
                dict(
                    direction=a + "-" + b,
                    id=r["id"],
                    blind_id=r["blind_id"],
                    grade=grade,
                    contributions=cs[r["id"]],
                )
            )
    return choices


def evaluate(edition):
    if edition == "iclr-2027":
        raise ValueError("use the separate post-publication join with verified seal")
    rows = labeled(edition, forecasts(edition))
    stats, cs = analyze(rows, edition)
    if edition == "iclr-2026":
        full = json.loads((OLD / "results.json").read_bytes())["editions"]["ICLR 2026"][
            "early"
        ]
        stats["human_entire_edition"] = {
            k: full[k] for k in ("n", "value", "ci", "by_grade")
        }
        paired = [r for r in rows if r["id"] in cs]
        stats["scope_sample"] = [
            r["blind_id"]
            for r in sorted(
                paired, key=lambda r: digest((SCOPE_SALT + r["blind_id"]).encode())
            )[:16]
        ]
        stats["case_selection"] = chosen(rows, cs)
    for r in rows:
        r["pair_contribution"] = cs.get(r["id"])
    jsonl(folder(edition) / "paper_results.jsonl.gz", rows)
    dump(folder(edition) / "results.json", stats)
    print(edition, {k: v["n"] for k, v in stats["panels"].items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("edition", choices=["iclr-2026", "neurips-2021"])
    evaluate(p.parse_args().edition)
