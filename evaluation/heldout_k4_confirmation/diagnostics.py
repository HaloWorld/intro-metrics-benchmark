from collections import Counter
from decimal import Decimal

import numpy as np

from evaluation.reliability_audit.statistics import bounded, divide, metric
from evaluation.rubric_v15_pilot.models import type_effects
from publication_review.reader import SYNC, SYNC_LONG

from .protocol import DIMS, REASONS
from .statistics import interval_delta, prop, quant_metric


def optional_mean_bounds(required, optional, low, high):
    def extreme(mandatory, candidates, fill, reverse):
        vals = sorted(
            (v if np.isfinite(v) else fill for v in candidates), reverse=reverse
        )
        total = sum(v if np.isfinite(v) else fill for v in mandatory)
        n = len(mandatory)
        possibilities = [total / n] if n else []
        for t in vals:
            total += t
            n += 1
            possibilities.append(total / n)
        if not possibilities:
            return None
        return float((max if reverse else min)(possibilities))

    return (
        extreme(required, optional, low, False),
        extreme(required, optional, high, True),
    )


def gradients(panel, aggs, human):
    out = {}
    editions = np.array([p["edition"] for p in panel.papers])
    accept = np.array([float(p["tier"] != "Reject") for p in panel.papers])
    for ed in sorted(set(editions)):
        ix = editions == ed
        sub = panel.sub(ix)
        byarm = {}
        for name, g in aggs.items():
            band = g["band"][ix]
            groups = {}
            for k in (0, 1, 2):
                inbin = band == k
                unknown = ~np.isfinite(band)
                row = {
                    "papers_classified_in_band": int(inbin.sum()),
                    "unknown_band": int(unknown.sum()),
                    "registered_edition": int(ix.sum()),
                }
                for measure, y, lo, hi in (
                    ("accept", accept[ix], 0, 1),
                    ("early_human", human[ix], 1, 10),
                ):
                    v = np.where(inbin, y, np.nan)
                    row[measure] = metric(
                        sub.mean(v), optional_mean_bounds(y[inbin], y[unknown], lo, hi)
                    )
                    row[measure]["n"] = int(np.isfinite(v).sum())
                groups[str(k)] = row
            byarm[name] = groups
        out[ed] = byarm
    return out


def type_checks(panel, aggs, reference):
    out = {"quantiles": {}, "cluster3": {}}
    typ = np.array([p["type"] for p in panel.papers])
    te = np.isin(typ, ["empirical", "theory"])
    centers = np.array(reference["centers"])
    scale = np.array(reference["scale"])
    for name, g in aggs.items():
        x = g["avg"]
        ok = g["ok"]
        qq = {}
        for t in ("method", "theory", "empirical", "resource"):
            mask = typ == t
            sub = panel.sub(mask)
            qq[t] = {
                "registered": int(mask.sum()),
                "valid": int((mask & ok).sum()),
                "scores": {
                    d: {
                        str(q): quant_metric(sub, x[mask, j], q, 0, 16 if j == 0 else 4)
                        for q in (0.1, 0.25, 0.5, 0.75, 0.9)
                    }
                    for j, d in enumerate(("total", *DIMS))
                },
            }
        out["quantiles"][name] = qq
        closest = (((x[:, None, 1:] - centers) / scale) ** 2).sum(2).argmin(1)
        c3 = ok & (closest == 2)
        n3 = panel.w @ c3.astype(float)
        n = panel.w @ ok.astype(float)
        mix = divide(panel.w @ (c3 & te).astype(float), n3)
        base = divide(panel.w @ (ok & te).astype(float), n)
        only = (g["hard"][:, 1] == 1) & ((g["hard"] == 1).sum(1) == 1)
        unknown = int((~ok).sum())
        m = int((c3 & te).sum())
        den = int(c3.sum())
        mix_m = metric(
            mix, optional_mean_bounds(te[c3].astype(float), te[~ok].astype(float), 0, 1)
        )
        base_m = bounded(panel, np.where(ok, te, np.nan), 0, 1)
        dimmeans = {
            dim: metric(
                divide(panel.w @ np.where(c3, x[:, j + 1], 0), n3),
                (0, 4) if unknown else None,
            )
            for j, dim in enumerate(DIMS)
        }
        selective = {
            t: prop(panel.sub(typ == t), np.where(ok[typ == t], only[typ == t], np.nan))
            for t in ("method", "theory", "empirical", "resource")
        }
        means = [dimmeans[d]["estimate"] for d in DIMS]
        out["cluster3"][name] = {
            "classified": int(ok.sum()),
            "members": den,
            "theory_empirical": m,
            "members_by_type": dict(Counter(typ[c3])),
            "fraction": prop(panel, np.where(ok, c3, np.nan)),
            "mean_dims": dimmeans,
            "theory_empirical_in_cluster": mix_m,
            "theory_empirical_overall": base_m,
            "mix_difference": interval_delta(mix_m, base_m, mix, base),
            "literal_mechanism_only_within_cluster": metric(
                divide(panel.w @ (c3 & only).astype(float), n3),
                (0, 1) if unknown else None,
            ),
            "literal_by_type": selective,
            "profile_reappears_descriptively": bool(
                den
                and means[1] < min(means[0], means[2], means[3])
                and mix[0] > base[0]
            ),
        }
    a, b = aggs["a"], aggs["b"]
    common = a["ok"] & b["ok"]
    effects = type_effects(panel, [g["avg"][:, :1] for g in (a, b)], common)
    for row in effects["models"].values():
        row["a"] = row.pop("V1")
        row["b"] = row.pop("V1.5")
    out["type_partial_r2"] = effects
    return out


def missing(panel, records, aggs):
    ids = np.asarray([[r["status"] for r in row] for row in records])
    red = np.asarray([[bool(r.get("redaction")) for r in row] for row in records])

    def counts(sub, mask):
        result = {}
        for reason in (*REASONS, "REDACTION"):
            hits = red[mask] if reason == "REDACTION" else ids[mask] == reason
            result[reason] = {
                "slots": int(hits.sum()),
                "papers": int(hits.any(1).sum()),
                "slot_rate": bounded(sub, hits.mean(1), 0, 1),
                "paper_rate": prop(sub, hits.any(1)),
            }
        return result

    allmask = np.ones(len(records), bool)
    overall = counts(panel, allmask)
    output = {
        "all": overall,
        "by_edition_tier": {},
        "availability": {},
        "slot_denominator": 8 * len(records),
        "paper_denominator": len(records),
    }
    strat = np.array([p["edition"] + "/" + p["tier"] for p in panel.papers])
    for key in sorted(set(strat)):
        m = strat == key
        output["by_edition_tier"][key] = {
            "papers": int(m.sum()),
            "slots": int(m.sum() * 8),
            "reasons": counts(panel.sub(m), m),
        }
    single = (ids == "valid").mean(1)
    single_m = bounded(panel, single, 0, 1)
    for n, g in aggs.items():
        m = prop(panel, g["ok"])
        output["availability"][n] = {
            "valid": m,
            "delta_vs_single": interval_delta(
                m, single_m, panel.mean(g["ok"]), panel.mean(single)
            ),
        }
    output["availability"]["single"] = single_m
    return output


def costing(panel, records, slots):
    n = len(records)
    paid = np.full((n, 8), np.nan)
    sync = paid.copy()
    reserve = np.empty((n, 8))
    for i, row in enumerate(records):
        for j, r in enumerate(row):
            info = r["billing"]
            u = info.get("usage")
            reserve[i, j] = float(slots[r["custom_id"]]["reserve_usd"])
            if info.get("usd") is not None:
                paid[i, j] = float(info["usd"])
            if u:
                sync[i, j] = float(
                    (SYNC_LONG if u["input_tokens"] > 272000 else SYNC).cost(u)
                )
    out = {
        "known_usd": str(
            sum(
                (
                    Decimal(r["billing"]["usd"])
                    for row in records
                    for r in row
                    if r["billing"].get("usd") is not None
                ),
                Decimal(0),
            )
        ),
        "unknown_slots": int((~np.isfinite(paid)).sum()),
        "by_k": {},
    }
    for k in (1, 3, 4):
        krow = {}
        for n, idx in (("a", slice(0, k)), ("b", slice(4, 4 + k))):
            part = {}
            for label, mult, data in (("batch", 1, paid), ("sync_equivalent", 2, sync)):
                m = data[:, idx]
                cap = reserve[:, idx] * mult
                val = m.sum(1)
                lo = np.nansum(m, axis=1).mean()
                hi = np.where(np.isfinite(m), m, cap).sum(1).mean()
                part[label] = metric(panel.mean(val), (lo, hi))
                part[label]["n"] = int(np.isfinite(val).sum())
            krow[n] = part
        if k == 1:
            # Single-run operating cost uses each of the eight sent slots equally.
            for label, mult, m in (("batch", 1, paid), ("sync_equivalent", 2, sync)):
                val = divide(np.nansum(m, 1), np.isfinite(m).sum(1))
                krow.setdefault("mean", {})[label] = metric(
                    panel.mean(val),
                    (
                        np.nan_to_num(m).mean(),
                        np.where(np.isfinite(m), m, reserve * mult).mean(),
                    ),
                )
        else:
            ind = list(range(k)) + list(range(4, 4 + k))
            for label, mult, m in (("batch", 1, paid), ("sync_equivalent", 2, sync)):
                part = m[:, ind]
                summed = np.stack([m[:, :k].sum(1), m[:, 4 : 4 + k].sum(1)], 1)
                val = divide(np.nansum(summed, 1), np.isfinite(summed).sum(1))
                krow.setdefault("mean", {})[label] = metric(
                    panel.mean(val),
                    (
                        np.nansum(part, 1).mean() / 2,
                        np.where(np.isfinite(part), part, reserve[:, ind] * mult)
                        .sum(1)
                        .mean()
                        / 2,
                    ),
                )
        out["by_k"][str(k)] = krow
    return out
