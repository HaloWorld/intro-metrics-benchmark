import numpy as np

from .data import DIM, ICLR, POP, TIERS, NAN, check
from .stats import (
    SEED,
    auc_interval,
    cluster_fit,
    concord,
    corr,
    cv_compare,
    hierarchy,
    partial,
    pca,
    ranks,
    wilson,
    z,
)


def subset(papers, name):
    return [p for p in papers if name == "联合" or p.corpus == name]


def cuts(x, y, harder):
    """Cumulative empirical thresholds plus best interior split and its stability."""
    x, y = np.round(x, 10), np.asarray(y, float)
    grid = np.unique(x)
    masks = x[:, None] <= grid if harder else x[:, None] >= grid
    n = masks.sum(0)
    pos = y @ masks
    pts = [(v, int(a), int(b), wilson(b, a)) for v, a, b in zip(grid, n, pos)]
    eligible = (n >= 8) & (len(x) - n >= 8)
    if not eligible.any():
        return pts, None

    def best(weights):
        upper = weights @ masks
        lower = weights.sum() - upper
        num = (weights * y) @ masks
        good = eligible & (upper >= 8) & (lower >= 8)
        if not good.any():
            return None
        diff = num / np.maximum(upper, 1) - ((weights @ y) - num) / np.maximum(lower, 1)
        # Maximize difference in the anticipated direction; inner ties prefer larger smaller arm.
        idx = max(np.flatnonzero(good), key=lambda j: (round(diff[j], 10), min(upper[j], lower[j]), -j))
        return idx, diff[idx]

    j, gap = best(np.ones(len(y)))
    rng = np.random.default_rng(SEED)
    boot = [
        b[0]
        for _ in range(500)
        if (b := best(rng.multinomial(len(y), np.ones(len(y)) / len(y)))) is not None
    ]
    return pts, (
        grid[j],
        int(n[j]),
        len(y) - int(n[j]),
        gap,
        np.mean(np.array(boot) == j) if boot else NAN,
    )


def outcome_curves(good):
    out = []
    for name in (*ICLR, "CCF A", "CCF A+B"):
        ps = [p for p in good if (p.edition == name if name in ICLR else p.corpus == "ccf_dev")]
        y = [
            p.tier != "Reject"
            if name in ICLR
            else p.tier in (("A",) if name == "CCF A" else ("A", "B"))
            for p in ps
        ]
        for attr in ("score", "hard"):
            out.append(
                dict(
                    name=name,
                    attr=attr,
                    n=len(ps),
                    y=y,
                    ps=ps,
                    result=cuts([getattr(p, attr) for p in ps], y, attr == "hard"),
                )
            )
    return out


def human_data(papers):
    ps = [p for p in papers if p.corpus == "screen" and len(p.good) == 3 and np.isfinite(p.human)]
    x = np.array([[p.score, *p.vec, p.hard] for p in ps])
    y = np.array([p.human for p in ps])
    ed = np.array([p.edition for p in ps])
    zx, zy = np.empty_like(x), np.empty_like(y)
    for e in sorted(set(ed)):
        ix = ed == e
        zx[ix], zy[ix] = z(x[ix]), z(y[ix])
    return ps, x, y, zx, zy


def item_structure(ps):
    ps = [p for p in ps if p.vgood]
    first = np.array([p.item_vector(p.vgood[0]) for p in ps])
    matrix = np.array([[corr(a, b) for b in first.T] for a in first.T])
    var = np.flatnonzero(first.std(0) > 0)
    order, _ = hierarchy(1 - np.nan_to_num(matrix[np.ix_(var, var)]))
    order = list(var[order]) + list(np.flatnonzero(first.std(0) == 0))
    avg = np.array([np.mean([p.item_vector(v) for v in p.vgood], axis=0) for p in ps])
    d = abs(avg[:, None] - avg[None, :]).mean(2)
    rows, _ = hierarchy(d)
    return dict(ps=ps, first=first, mat=matrix, order=order, avg=avg, rows=rows, pca=pca(first))


def transitions(ps, all_pairs):
    counts = np.zeros((4, 9, 9), dtype=int)
    n = pairs = 0
    for p in ps:
        rr = p.pairs() if all_pairs else ([p.pair()] if p.pair() else [])
        n += bool(rr)
        pairs += len(rr)
        for a, b in rr:
            for dim, (i, j) in enumerate(zip(a["dims"], b["dims"])):
                counts[dim, int(2 * i), int(2 * j)] += 1
    cross = np.array(
        [[m[: k + 1, k + 1 :].sum() + m[k + 1 :, : k + 1].sum() for k in range(8)] for m in counts]
    )
    return dict(n=n, pairs=pairs, counts=counts, cross=cross)


def evidence(ps, votes):
    out, cov, claims = [], [], []
    adjud = {tuple(v["claims"]): v["same"] for v in votes.values()}
    for p in ps:
        pair = p.pair()
        if pair:
            a, b = [r["pack"] for r in pair]
            js = []
            for d in DIM:
                left, right = set(a["excerpt_ids"][d]), set(b["excerpt_ids"][d])
                js.append(len(left & right) / len(left | right) if left | right else 1.0)
            jac = np.mean(js)
            dy = abs(pair[0]["total"] - pair[1]["total"])
            if p.judges:
                ca, cb = a["main_claim_zh"], b["main_claim_zh"]
                claims.append((ca == cb, True if ca == cb else adjud[(ca, cb)], a == b))
        else:
            jac = dy = NAN
        scopes = [len(r["scope_qualifiers"]) for r in p.vgood]
        cov.append((p, dy, [p.words, p.blocks, jac, np.mean(scopes) if scopes else NAN]))
        if p.judges:
            e = [p.judges[k] for k in ("e1_j1", "e1_j2", "e2_j1", "e2_j2")]
            t = np.array([r.get("total", NAN) for r in e]).reshape(2, 2)
            same = abs(t[:, 0] - t[:, 1])
            within = np.mean(same[np.isfinite(same)]) if np.isfinite(same).any() else NAN
            switch = abs(np.diff(t.mean(1))[0])
            out.append((p, within, switch, t))
    check(len(adjud) == sum(not c[0] for c in claims), "主张语义复核配对不完整")
    return out, cov, claims


def cluster_name(c):
    if max(c) < 1.65:
        return "四维普遍偏低"
    if c[2] < 1.25:
        return "证据匹配偏低"
    if c[1] < 1.4:
        return "机制解释偏低"
    if c[0] >= 2.6 and c[3] >= 2.5:
        return "推进与下游较强"
    return "四维围绕两分"


def missing(papers):
    sc = subset(papers, "screen")
    op = [p for p in sc if p.tier in ("Oral", "Poster")]
    y, ed = [p.tier == "Oral" for p in op], [p.edition for p in op]
    res = []
    for mode in ("r1", "r2", "r3", "可用均值", "三轮齐备"):
        s = [
            p.runs[mode].get("total", NAN)
            if mode.startswith("r")
            else p.score
            if mode == "可用均值" or len(p.good) == 3
            else NAN
            for p in op
        ]
        res.append((mode, int(np.isfinite(s).sum()), concord(s, y, ed), auc_interval(s, y, ed)))
    return res


def case_sets(papers):
    hi = sorted(
        (p for p in papers if p.tier == "Reject" and p.score >= 8.5), key=lambda p: (-p.score, p.id)
    )
    lo = sorted(
        (p for p in papers if p.tier in TIERS[1:4] and p.score < 6.5), key=lambda p: (p.score, p.id)
    )
    jmp = [
        p
        for p in papers
        if len(p.good) >= 2 and (p.spread >= 1.5 or len({min(r["dims"]) >= 2 for r in p.good}) > 1)
    ]
    jmp.sort(key=lambda p: (-p.spread, p.id))
    shifts, partners = {}, {}
    for corpus in ("screen", "ccf_dev"):
        ps = [p for p in papers if p.corpus == corpus and len(p.vgood) == 2 and p.pair()]
        v1 = np.array([np.mean([r["total"] for r in p.pair()]) for p in ps])
        v2 = np.array([np.mean([r["total"] for r in p.vgood]) for p in ps])
        first_pct = (ranks(v1) - 1) / (len(ps) - 1)
        second_pct = (ranks(v2) - 1) / (len(ps) - 1)
        d = second_pct - first_pct
        for j, p in enumerate(ps):
            others = [k for k in range(len(ps)) if (v1[k] - v1[j]) * (v2[k] - v2[j]) < 0]
            if others:
                k = max(others, key=lambda i: abs(d[i] - d[j]))
                partners[p.id] = (ps[k].id, v1[k], v2[k])
                shifts[p.id] = (d[j], v1[j], v2[j], first_pct[j], second_pct[j])
    rev = sorted((p for p in papers if p.id in shifts), key=lambda p: (shifts[p.id][0], p.id))
    return (
        [hi[:4], lo[:4], jmp[:4], rev[:2] + rev[-2:][::-1]],
        [len(hi), len(lo), len(jmp), len(rev)],
        shifts,
        partners,
    )


def analyze(ps, aux):
    good = [p for p in ps if p.good]
    human = human_data(ps)
    cdata = {}
    for pop in POP:
        pp = subset(good, pop)
        x = np.array([p.vec for p in pp])
        fits, best = cluster_fit(x)
        cdata[pop] = dict(ps=pp, x=x, fits=fits, best=best, pca=pca(x))
        if pop == "联合":
            for p, lab in zip(pp, best["lab"]):
                p.cluster = int(lab) + 1
    ic = [p for p in good if p.edition in ICLR]
    ccf = subset(good, "ccf_dev")
    inc, cv = {}, {}
    for title, pp, y, strata, rank in (
        ("同届录用", ic, [p.tier != "Reject" for p in ic], [p.edition for p in ic], False),
        ("CCF 有序分区", ccf, [TIERS.index(p.tier) - 4 for p in ccf], ["CCF"] * len(ccf), True),
        ("早期人类均分", human[0], human[4], [p.edition for p in human[0]], False),
    ):
        x = np.array([p.vec for p in pp])
        if title == "早期人类均分":
            x = human[3][:, 1:5]
        inc[title] = (len(pp), partial(x, y, strata, rank))
        if title != "早期人类均分":
            cv[title] = cv_compare(
                x, y, strata, [str(v) + "/" + str(t) for v, t in zip(strata, y)], not rank
            )
    return dict(
        curves=outcome_curves(good),
        human=human,
        items=item_structure(ps),
        clusters=cdata,
        inc=inc,
        cv=cv,
        trans=[transitions(ps, b) for b in (False, True)],
        evidence=evidence(ps, aux["votes"]),
        op=missing(ps),
        cases=case_sets(ps),
    )
