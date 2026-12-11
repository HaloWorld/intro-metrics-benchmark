"""Separate-cohort human anchors, validated arm scores and strictly held-out Ridge predictions."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from zlib import crc32
import numpy as np
from .common import RUN as OUT, order, read, write
from .protocol import ARMS, AXES, DIMS, check_answer, citation_diagnostics
from ..data import bound_file, digest
from .. import statistics as st


def single_auc(papers):
    by = {}
    merge = []
    for ed, g in st.by_edition(papers).items():
        vals = sorted({x for p in g for x in p["ratings"]})
        dist = np.array([[p["ratings"].count(x) / len(p["ratings"]) for x in vals] for p in g])
        acc = np.array([p["tier"] != "Reject" for p in g])
        n = int(acc.sum() * (~acc).sum())
        w = st.bootstrap([p["tier"] for p in g], st.SEED + crc32(ed.encode()))
        arr = np.full(len(w), np.nan)
        if n:
            positive = w[:, acc] @ dist[acc]
            negative = w[:, ~acc] @ dist[~acc]
            arr = (positive * (negative.cumsum(axis=1) - negative / 2)).sum(axis=1) / n
        by[ed] = st.estimate(arr)
        merge.append((arr, n))
    return {"editions": by, "pooled_within_edition": st.estimate(st.combine(merge))}


def high_tier(papers, arms):
    rows_ = [p for p in papers if p["tier"] in ("Oral", "Spotlight", "Poster")]
    result = {}
    series = defaultdict(list)
    for ed, g in st.by_edition(rows_).items():
        w = st.bootstrap([p["tier"] for p in g], st.SEED + crc32(ed.encode()))
        flag = [p["tier"] != "Poster" for p in g]
        result[ed] = {}
        for arm in arms:
            a, n = st.auc([p["scores"][arm] for p in g], flag, w)
            result[ed][arm] = dict(pairs=n, **st.estimate(a))
            series[arm].append((a, n))
    return {
        "editions": result,
        "pooled_within_edition": {a: st.estimate(st.combine(series[a])) for a in arms},
    }


def summary_scores(papers, mapping, fields):
    group = [
        dict(p, scores=mapping[p["blind_id"]])
        for p in papers
        if all(mapping.get(p["blind_id"], {}).get(f) is not None for f in fields)
    ]
    return {
        "eligible_n": len(papers),
        "scored_n": len(group),
        "missing": st.proportion(len(papers) - len(group), len(papers)),
        "metrics": st.model_metrics(group, fields, reference=fields[0] if len(fields) > 1 else None),
        "oral_spotlight_vs_poster_auc": high_tier(group, fields),
        "distribution": {f: st.score_distribution([p["scores"][f] for p in group]) for f in fields},
    }


def anchors(group, old):
    g = [p for p in group if p["role"] == "screen"]
    return {
        "human": st.human_baseline(group),
        "single_reviewer_auc": single_auc(group),
        "screen_overlap": len(g),
        "historical_on_overlap": {
            mode: summary_scores(g, old, [mode]) for mode in ("numbered", "black", "verify")
        },
        "historical_same_papers": summary_scores(g, old, ["numbered", "black", "verify"]),
    }


def fold_map(group):
    """Assign folds without outcomes from early scores or model reads."""
    if len({p["family"] for p in group}) != len(group):
        raise ValueError("duplicate family in cohort")
    bins = defaultdict(list)
    loads = [0] * 5
    mapping = {}
    for p in group:
        bins[p["edition"], p["tier"] != "Reject", p["type"]].append(p)
    for label, g in sorted(bins.items(), key=lambda item: (-len(item[1]), str(item[0]))):
        fs = sorted(range(5), key=lambda i: (loads[i], order(str(i), str(label))))
        for j, p in enumerate(sorted(g, key=lambda v: order(v["blind_id"], "OOF-fold"))):
            f = fs[j % 5]
            mapping[p["blind_id"]] = f
            loads[f] += 1
    return mapping


def oof(group, r1, r2, alpha=1.0):
    folds = fold_map(group)
    first = {}
    second = {}
    training = {}
    for test in range(5):
        train = [p for p in group if folds[p["blind_id"]] != test and p["blind_id"] in r1]
        held = [p["blind_id"] for p in group if folds[p["blind_id"]] == test]
        training[str(test)] = {
            "train_ids": [p["blind_id"] for p in train],
            "held_out_ids": held,
            "alpha": alpha,
        }
        if len(train) < 2 or not held:
            continue
        x = np.array([r1[p["blind_id"]] for p in train], dtype=float)
        y = np.array([mean(p["ratings"]) for p in train])
        observed = np.isfinite(x)
        center = np.divide(
            np.nansum(x, axis=0),
            observed.sum(axis=0),
            out=np.zeros(x.shape[1]),
            where=observed.any(axis=0),
        )
        x = np.where(observed, x, center)
        scale = x.std(axis=0)
        scale[scale < 1e-10] = 1
        z = (x - center) / scale
        beta = np.linalg.solve(z.T @ z + alpha * np.eye(z.shape[1]), z.T @ (y - y.mean()))
        training[str(test)].update(
            imputation=center.tolist(), scale=scale.tolist(), coefficients=beta.tolist()
        )
        for k in held:
            for values, result in ((r1, first), (r2, second)):
                if k in values:
                    v = np.asarray(values[k], dtype=float)
                    result[k] = float(
                        y.mean() + ((np.where(np.isfinite(v), v, center) - center) / scale) @ beta
                    )
    return first, second, training


def stability(group, r1, r2):
    target = [p for p in group if p["stability"]]
    delta = []
    for p in target:
        k = p["blind_id"]
        if k in r1 and k in r2:
            delta.append(
                {
                    "blind_id": k,
                    "r1": r1[k],
                    "r2": r2[k],
                    "delta": r2[k] - r1[k],
                    "absolute_difference": abs(r2[k] - r1[k]),
                }
            )
    rho = None
    if len(delta) >= 3:
        pts = [[(v["r1"], v["r2"])] for v in delta]
        tier = {p["blind_id"]: p["tier"] for p in target}
        rho = st.estimate(st.rank_correlation(pts, st.bootstrap([tier[v["blind_id"]] for v in delta])))
    sem = float(np.sqrt(mean(x["delta"] ** 2 for x in delta) / 2)) if delta else None
    return dict(
        target=len(target),
        jump_ge_1=st.proportion(sum(x["absolute_difference"] >= 1 for x in delta), len(delta)),
        jump_ge_0_5=st.proportion(sum(x["absolute_difference"] >= 0.5 for x in delta), len(delta)),
        SEM=sem,
        halfwidth95=1.96 * sem if sem is not None else None,
        mean_signed_difference=mean(x["delta"] for x in delta) if delta else None,
        paired=len(delta),
        rho=rho,
        per_paper=delta,
        mean_absolute_difference=mean(x["absolute_difference"] for x in delta) if delta else None,
        exact_agreement=st.proportion(sum(x["delta"] == 0 for x in delta), len(delta)),
    )


def v1_source(row):
    """Recover exactly the numbered excerpts actually submitted, using only the frozen request."""
    import json
    import re
    from scripts.reviewer_criteria.v2_indexed import excerpts

    numbered = json.loads(row["body"]["input"][1]["content"])["introduction"]
    parts = re.split(r"(?m)^\[(\d+)\] ", numbered)
    ids = parts[1::2]
    texts = [x.removesuffix("\n") for x in parts[2::2]]
    if parts[0] or ids != [str(i + 1) for i in range(len(texts))] or not texts:
        raise ValueError("invalid frozen V1 excerpt enumeration")
    source = "\n\n".join(texts)
    if [source[a:b] for a, b in excerpts(source)] != texts:
        raise ValueError("V1 passage boundary mismatch")
    return source


def consume(group, manifest, receipt_dir, cards, v1_diagnoses):

    answers = {}
    statuses = {}
    citations = {}
    for p in group:
        k = p["blind_id"]
        pkt = read(bound_file(OUT / "packets", k + ".json", p["packet_sha256"]))
        for rep in ("r1", "r2"):
            for arm in ("V1", *ARMS):
                cid = k + "-" + arm + "-" + rep
                if cid not in manifest:
                    continue
                m = manifest[cid]
                path = receipt_dir / (cid + ".json")
                if not path.exists():
                    statuses[cid] = "not_run"
                    continue
                r = read(path)
                a = r.get("answer")
                state = r.get("status")
                if (
                    r.get("fingerprint") != cid
                    or r.get("template_sha256") != m["sha256"]
                    or r.get("route") != "Batch"
                ):
                    state = "wrong_request"
                if state == "completed":
                    if r.get("model") != "gpt-6.2-sol" or not r.get("response_id"):
                        state = "unbound_response"
                    elif m["dependency"] and not (receipt_dir / (m["dependency"] + ".json")).exists():
                        state = "missing_claim_receipt"
                    else:
                        from .dispatch import materialize

                        try:
                            row, fp = materialize(m, manifest, receipt_dir)
                            if r.get("sent_sha256") != fp:
                                state = "wrong_bound_payload"
                        except (OSError, ValueError, KeyError, TypeError):
                            state = "invalid_claim_binding"
                if state == "completed":
                    if arm == "V1":
                        finding = v1_diagnoses.get(cid)
                        state = finding["state"] if finding else "missing_original_v1_output"
                        if state == "scored":
                            answers[cid] = finding["strict_score"]
                    else:
                        state = check_answer(arm, a, pkt, cards[k])
                        diag = citation_diagnostics(arm, a, pkt, cards[k])
                        if diag is not None:
                            citations[cid] = diag
                        if state == "scored":
                            answers[cid] = a["result"]
                if state == "dependency_abstained":
                    state = r.get("reason") or state
                statuses[cid] = state
    return answers, statuses, citations


def distribution(values):
    info = st.score_distribution(list(values))
    info["iqr"] = info["p75"] - info["p25"] if info["n"] else None
    return info


def full_auc_bounds(group, values):
    total = observed = 0
    credit = 0.0
    for _, edition in st.by_edition(group).items():
        pos = [p["blind_id"] for p in edition if p["tier"] != "Reject"]
        neg = [p["blind_id"] for p in edition if p["tier"] == "Reject"]
        total += len(pos) * len(neg)
        for a in pos:
            for b in neg:
                if a in values and b in values:
                    observed += 1
                    credit += 1 if values[a] > values[b] else 0.5 if values[a] == values[b] else 0
    return {
        "observed_pairs": observed,
        "all_pairs": total,
        "bounds": [credit / total, (credit + total - observed) / total] if total else None,
    }


def paired(g, reference, treatment):
    pool = [
        dict(p, scores={"reference": reference[k], "treatment": treatment[k]})
        for p in g
        if (k := p["blind_id"]) in reference and k in treatment
    ]
    out = st.model_metrics(pool, ["reference", "treatment"], reference="reference")

    def entry(r):
        return {
            "n": r["n"],
            "reference": r["arms"]["reference"],
            "treatment": r["arms"]["treatment"],
            "delta": r["delta_vs_v1"]["treatment"],
        }

    return {
        "pooled": entry(out["pooled_within_edition"]),
        "editions": {k: entry(v) for k, v in out["editions"].items()},
    }


def citations_summary(items):
    quotes = [q for d in items for q in d["quotes"]]
    priors = [p for d in items for p in d["prior_ids"]]
    return {
        "score_attempts": len(items),
        "quotes": len(quotes),
        "block_exact": st.proportion(sum(q["block_exact"] for q in quotes), len(quotes)),
        "global_unique": st.proportion(
            sum(q["global_unique"] and q["block_exact"] for q in quotes), len(quotes)
        ),
        "locations": dict(Counter(q["location"] for q in quotes)),
        "all_block_exact": st.proportion(sum(d["all_block_exact"] for d in items), len(items)),
        "strict_papers": st.proportion(sum(d["strict"] for d in items), len(items)),
        "prior_ids_legal": st.proportion(sum(p["legal"] for p in priors), len(priors)),
    }


def extract_reads(g, arm, answers):
    raw = {"r1": {}, "r2": {}}
    features = {r: {} for r in raw}
    plus = {r: {} for r in raw}
    folds = {}
    for rep in raw:
        for p in g:
            k = p["blind_id"]
            record = answers.get(f"{k}-{arm}-{rep}")
            if record is None:
                continue
            if arm == "V1":
                raw[rep][k] = {"V1": record}
                continue
            x = [record["dimensions"][d]["score"] for d in DIMS]
            raw[rep][k] = {"equal": mean(x), "direct": record["overall"]}
            features[rep][k] = x
            if arm in ("B", "D"):
                encoding = {"none": 0, "minor": 1, "major": 2, "uncertain": np.nan}
                plus[rep][k] = x + [encoding[record["risks"][a]["level"]] for a in AXES]
    runs = [] if arm == "V1" else [("oof_ridge", features)]
    if arm in ("B", "D"):
        runs.append(("oof_ridge_plus_risks", plus))
    for method, vec in runs:
        first, second, folds[method] = oof(g, vec["r1"], vec["r2"])
        for rep, cal in (("r1", first), ("r2", second)):
            for k, v in cal.items():
                raw[rep][k][method] = v
    return raw, features, folds


def score_cohort(g, answers, status, citations):
    arms = {}
    r1_scores = {}
    for arm in ("V1", *ARMS):
        raw, features, folds = extract_reads(g, arm, answers)
        methods = ["V1"] if arm == "V1" else ["equal", "direct", *folds]
        out = arms[arm] = {"folds": folds, "scores_r1": raw["r1"], "scores_r2": raw["r2"], "methods": {}}
        if arm != "V1":
            out["dimension_distributions"] = {
                d: distribution(v[i] for v in features["r1"].values()) for i, d in enumerate(DIMS)
            }
            out["citation_audit"] = {
                rep: citations_summary(
                    [v for k, v in citations.items() if k.endswith("-" + arm + "-" + rep)]
                )
                for rep in raw
            }
        for f in methods:
            first, second = [{k: v[f] for k, v in raw[rep].items() if f in v} for rep in raw]
            r1_scores[arm, f] = first
            m = out["methods"][f] = summary_scores(g, raw["r1"], [f])
            m["distribution"] = distribution(first.values())
            m["full_denominator_auc"] = full_auc_bounds(g, first)
            if arm != "V1":
                strict = {
                    k: {f: v} for k, v in first.items() if citations[k + "-" + arm + "-r1"]["strict"]
                }
                m["strict_citations"] = summary_scores(g, strict, [f])
                exact = {
                    k: {f: v}
                    for k, v in first.items()
                    if citations[k + "-" + arm + "-r1"]["all_block_exact"]
                }
                m["all_block_exact_sensitivity"] = (
                    m["strict_citations"] if exact == strict else summary_scores(g, exact, [f])
                )
                m["stability"] = stability(g, first, second)
                target = [p for p in g if p["stability"]]
                if target:
                    avg = {k: (first[k] + second[k]) / 2 for k in first.keys() & second.keys()}
                    m["k2_vs_k1"] = paired(target, first, avg)
            comparisons = {}
            if arm != "V1":
                comparisons["V1"] = paired(g, r1_scores["V1", "V1"], first)
            if arm not in ("V1", "A"):
                a_method = "oof_ridge" if f == "oof_ridge_plus_risks" else f
                comparisons["A"] = paired(g, r1_scores["A", a_method], first)
            if f == "oof_ridge_plus_risks":
                comparisons["same_arm_ridge"] = paired(g, r1_scores[arm, "oof_ridge"], first)
            m["paired"] = comparisons
    return {
        "n": len(g),
        "arms": arms,
        "status_per_request": status,
        "status": {
            arm: dict(Counter(s for k, s in status.items() if k.split("-")[1] == arm))
            for arm in ("V1", *ARMS)
        },
    }


def evaluate(receipts=None):
    roster = [
        dict(p, complete=True, ratings=p["bound_scores"])
        for p in read(OUT / "cohorts.lock.json")["papers"]
    ]
    bill = read(OUT / "billing.json")
    for suffix, field in (
        ("cohorts.lock.json", "cohort_sha256"),
        ("cards.json", "cards_sha256"),
        ("request-manifest.json", "manifest_sha256"),
    ):
        if digest(OUT / suffix) != bill[field]:
            raise ValueError("unbound evaluation inputs")
    manifest = read(OUT / "request-manifest.json")
    cards = read(OUT / "cards.json")
    root = OUT / "receipts" if receipts is None else Path(receipts).resolve()
    if not root.is_relative_to(OUT):
        raise ValueError("receipts outside Stage 1B")
    from .v1_control import audit as audit_v1

    audited = audit_v1(root)
    v1_diagnoses = audited["originals"]
    result = {}
    for cohort in ("main", "pdf"):
        g = [p for p in roster if p["cohort"] == cohort]
        answers, status, citations = consume(g, manifest, root, cards, v1_diagnoses)
        write(OUT / "audit" / ("citations-" + cohort + ".json"), citations)
        result[cohort] = score_cohort(g, answers, status, citations)
        alt = {
            p["blind_id"]: v["order_normalized_score"]
            for p in g
            if (v := v1_diagnoses.get(p["blind_id"] + "-V1-r1", {})).get("order_normalized_valid")
        }
        sensitivity = summary_scores(
            g, {k: {"V1_order_normalized": v} for k, v in alt.items()}, ["V1_order_normalized"]
        )
        sensitivity["paired_arms"] = {}
        for arm in ARMS:
            v = result[cohort]["arms"][arm]
            sensitivity["paired_arms"][arm] = {
                m: paired(g, alt, {k: s[m] for k, s in v["scores_r1"].items() if m in s})
                for m in v["methods"]
            }
        result[cohort]["v1_order_normalized_sensitivity"] = sensitivity
    result["anchors"] = read(OUT / "human-and-anchors.json")
    result["specification"] = {
        "SEM": "sqrt(mean((r2-r1)^2)/2), single reading; halfwidth=1.96*SEM",
        "risk_features": "none=0,minor=1,major=2,uncertain=train-fold mean; all missing in training implies zero",
        "intervals": "1999 tier-stratified paper bootstrap replicates, OOF predictions fixed; Wilson for rates",
        "missing": "Available-pair Spearman; AUC bounds assign unobserved within-edition pairs 0 or 1; ties count 0.5",
        "strict": "All local quotes exact within block in main body or appendix; all required external IDs legal. Global uniqueness is descriptive.",
    }
    write(OUT / "evaluation.json", result)
    return result
