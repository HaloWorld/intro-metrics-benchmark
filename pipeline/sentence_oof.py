"""Paper-level splits, exact tie handling and paired inference for sentence localization."""

from itertools import combinations

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import rankdata

from . import backtest_stats as stats, sentence_alpha as alpha, sentence_semantics as sem

KS = (1, 3, 5)
NONLONG_MAX_TOKENS = 40
METRICS = ("auc", "hit1", "hit3", "hit5")
METHODS = ("rank", "logit")
PAIRED_DRAWS = 19999
PAIR = "usc_plus_long"


def feature_sets(with_llm=False):
    base = tuple(k for k in alpha.OLD if k != "adj_sent_overlap_min")
    sets = {"A": ("char_len",), "B": base, "C": base + alpha.IR, "D": base + alpha.IR + sem.SEM}
    if with_llm:
        sets["E"] = sets["D"] + sem.LLM
    return sets


def labels_for(row, anchor):
    if row["content_sha256"] != anchor["content_sha256"]:
        raise ValueError(f"{row['doc_id']}: stale anchor")
    bid, (lo, hi) = anchor["block_id"], anchor["char_span"]
    y = np.array(
        [
            s["block_id"] == bid and s["char_span"][0] < hi and lo < s["char_span"][1]
            for s in row["sentences"]
        ]
    )
    if not y.any() or y.all():
        raise ValueError(f"{row['doc_id']}: unusable official anchor")
    return y


def single_scores(row):
    scores = {k: np.asarray(v, dtype=float) for k, v in row["scores"].items()}
    scores["random"] = np.zeros(len(row["tokens"]))
    scores[PAIR] = scores[alpha.USC] + scores[alpha.LONG]
    return scores


def chance(y):
    n, p = len(y), int(y.sum())
    return np.array([1 - stats.miss_chance(n, p, min(n, k)) for k in KS])


def measurements(scores, masks):
    """One paper; supports a single positive mask or a stack of within-paper null draws."""
    n = masks.shape[-1]
    p = masks.sum(axis=-1)
    auc = (masks @ rankdata(scores) - p * (p + 1) / 2) / (p * (n - p))
    return np.stack([auc, *(stats.top_hits(scores, masks, k) for k in KS)], axis=-1)


def null_masks(key, y):
    rng = np.random.default_rng([stats.SEED, *key.encode()])
    return np.vstack((y, rng.permuted(np.tile(y, (stats.DRAWS, 1)), axis=1)))


def summary(observed, baseline):
    ms = np.mean(observed, axis=0)
    record = dict(zip(METRICS, ms, strict=True))
    for i, k in enumerate(KS):
        record[f"random{k}"] = baseline[i]
        record[f"lift{k}"] = ms[i + 1] / baseline[i]
    return record


def nonlong_table(keys, rows, labels, scores_by_name):
    """Re-rank saved sentence scores among eligible short sentences in each paper."""
    observed = {name: [] for name in scores_by_name}
    chances = []
    for i, key in enumerate(keys):
        take = np.asarray(rows[key]["tokens"]) <= NONLONG_MAX_TOKENS
        restricted = labels[key][take]
        if restricted.any() and not restricted.all():
            chances.append(chance(restricted))
            for name, scores in scores_by_name.items():
                observed[name].append(measurements(np.asarray(scores[i])[take], restricted))
    if not chances:
        return {name: {"n": 0} for name in scores_by_name}
    baseline = np.mean(chances, axis=0)
    return {
        name: dict(n=len(chances), **summary(values, baseline)) for name, values in observed.items()
    }


def single_table(keys, rows, scored, labels, names, family):
    tables = {name: [] for name in names}
    chances = []
    for key in keys:
        y = labels[key]
        masks = null_masks(key, y)
        chances.append(chance(y))
        for name in names:
            scores = scored[key][name]
            tables[name].append(measurements(scores, masks))
    short = nonlong_table(
        keys, rows, labels, {name: [scored[k][name] for k in keys] for name in names}
    )
    out = {}
    for name in names:
        avg = np.mean(tables[name], axis=0)
        obs, null = avg[0], avg[1:]
        p = (1 + (null >= obs - 1e-12).sum(axis=0)) / (1 + len(null))
        out[name] = dict(
            n=len(keys),
            **summary([obs], np.mean(chances, axis=0)),
            p=dict(zip(METRICS, p, strict=True)),
            q={},
            nonlong=short[name],
        )
    for metric in METRICS:
        adjusted = stats.bh({k: out[k]["p"][metric] for k in family})
        for k in names:
            out[k]["q"][metric] = adjusted.get(k)
    return out


def alarm(scores):
    return [float(np.max(scores)), float(np.mean(np.sort(scores)[-3:]))]


def train_arrays(train, columns):
    x = np.concatenate([d["x"][:, columns] for d in train])
    y = np.concatenate([d["y"] for d in train])
    w = np.concatenate([np.where(d["y"], 1 / d["y"].sum(), 1 / (~d["y"]).sum()) for d in train])
    return x, y, w


def predict(train, targets, columns):
    """Fit every transformation on train. Prediction only needs target features."""
    x, y, weights = train_arrays(train, columns)
    xt = np.concatenate([t["x"][:, columns] for t in targets])
    rank_score = np.zeros(len(xt))
    for j, column in enumerate(x.T):
        ref = np.sort(column)
        if ref[0] == ref[-1]:
            rank_score += 0.5
            continue
        rank_score += (
            np.searchsorted(ref, xt[:, j], side="left")
            + np.searchsorted(ref, xt[:, j], side="right")
        ) / (2 * len(ref))
    rank_score /= x.shape[1]
    mean, scale = x.mean(0), x.std(0)
    scale[scale < 1e-12] = 1
    z, zt = (x - mean) / scale, (xt - mean) / scale

    def objective(params):
        beta, intercept = params[:-1], params[-1]
        logits = z @ beta + intercept
        loss = weights @ (np.logaddexp(0, logits) - y * logits) + (beta @ beta) / 2
        error = weights * (expit(logits) - y)
        return loss, np.r_[z.T @ error + beta, error.sum()]

    fit = minimize(
        objective,
        np.zeros(z.shape[1] + 1),
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 200, "ftol": 1e-11, "gtol": 1e-7},
    )
    if not fit.success:
        raise RuntimeError(f"L2 fit failed: {fit.message}")
    probability = expit(zt @ fit.x[:-1] + fit.x[-1])
    cuts = np.cumsum([len(t["x"]) for t in targets])[:-1]
    return dict(rank=np.split(rank_score, cuts), logit=np.split(probability, cuts))


def choice(means):
    # Dict order resolves exact ties in favor of the simpler tier, then equal ranks.
    return max(means, key=lambda name: (means[name][2], means[name][0]))


def lopo(docs, controls, columns):
    """Outer predictions, plus model selection re-run strictly inside each outer fold."""
    keys = list(docs)
    candidates = [f"{tier}_{mode}" for tier in columns if tier != "A" for mode in METHODS]
    observed = {f"{tier}_{mode}": [] for tier in columns for mode in METHODS}
    alarms = {name: [] for name in observed}
    predictions = {name: [] for name in observed}
    for key in keys:
        train = [docs[k] for k in keys if k != key]
        targets = [docs[key], *controls]
        for tier, cols in columns.items():
            fitted = predict(train, targets, cols)
            for mode, (held, *outside) in fitted.items():
                name = f"{tier}_{mode}"
                predictions[name].append(held)
                observed[name].append(measurements(held, docs[key]["y"]))
                # One held case versus each of 87 controls scored by the very same fit.
                if outside:
                    case, ctrl = np.array(alarm(held)), np.array([alarm(v) for v in outside])
                    alarms[name].append(((case > ctrl) + 0.5 * (case == ctrl)).mean(axis=0))
    inner = {k: {name: [] for name in candidates} for k in keys}
    # The same leave-two-out fit serves two inner folds without using either paper.
    for first, second in combinations(keys, 2):
        train = [docs[k] for k in keys if k not in (first, second)]
        for tier, cols in columns.items():
            if tier == "A":
                continue
            for mode, (a, b) in predict(train, [docs[first], docs[second]], cols).items():
                name = f"{tier}_{mode}"
                inner[first][name].append(measurements(b, docs[second]["y"]))
                inner[second][name].append(measurements(a, docs[first]["y"]))
    choices = {k: choice({name: np.mean(v, axis=0) for name, v in inner[k].items()}) for k in keys}
    for collection in (observed, predictions, alarms):
        if collection is alarms and not controls:
            continue
        collection["nested_choice"] = [collection[choices[k]][i] for i, k in enumerate(keys)]
    winner = choice({name: np.mean(observed[name], axis=0) for name in candidates})
    return observed, predictions, alarms, choices, winner


def paired(tested, baselines):
    """Two-sided paired sign flips. Holm covers the full fixed comparison family."""
    n = len(next(iter(baselines.values())))
    signs = np.random.default_rng(stats.SEED).choice([-1, 1], (PAIRED_DRAWS, n))
    flat = []
    for name, obs in tested.items():
        for base, ref in baselines.items():
            for metric, j in (("hit3", 2), ("auc", 0)):
                diff = np.asarray(obs)[:, j] - np.asarray(ref)[:, j]
                delta = diff.mean()
                p = (1 + (abs(signs @ diff / n) >= abs(delta) - 1e-12).sum()) / (1 + PAIRED_DRAWS)
                flat.append(dict(model=name, baseline=base, metric=metric, delta=delta, p=p))
    prev = 0
    for i, row in enumerate(sorted(flat, key=lambda r: r["p"])):
        prev = max(prev, min(1, (len(flat) - i) * row["p"]))
        row["p_holm"] = prev
    return flat
