import numpy as np

from .analysis import subset
from .data import CARRIERS, DNAME, ED, ITEMS, NAME, POP, SHORT, TIERS, TYPES
from .stats import SEED, corr, hierarchy
from .svg import INK, MUTED, PAL, Panel, SVG, blend, fill, grid, limits, matrix, num


def boxplots(ps, tier):
    names = (
        [("screen", TIERS[:4]), ("ccf_dev", TIERS[4:])]
        if tier
        else [("type", TYPES), ("carrier", CARRIERS)]
    )
    key = "1A" if tier else "1B"
    good = [p for p in ps if p.good]
    s, boxes = grid(
        "图 " + key + "　" + ("不同结果档次的引言分数" if tier else "稿型与材料载体的引言分数"),
        f"登记 n={len(ps)}，可用 n={len(good)} 篇。点为篇均值，箱为四分位区间，横线为中位数，须至 1.5×IQR 内最远观测。总分底色标出 7–9 分。",
        10,
    )
    rng = np.random.default_rng(SEED)
    for j, label in enumerate(("总分", *DNAME)):
        for i, (field, keys) in enumerate(names):
            groups = [[p for p in good if (p.tier if tier else getattr(p, field)) == k] for k in keys]
            title = NAME.get(field, {"type": "稿型", "carrier": "载体"}.get(field, field))
            scale = (0, 16) if not j else (0, 4)
            xt = [(g, NAME[k] + f" ({len(group)})") for g, (k, group) in enumerate(zip(keys, groups))]
            a = Panel(
                s,
                boxes[2 * j + i],
                title + " · " + label,
                (-0.55, 3.55),
                scale,
                "结果档次（有效篇数）"
                if tier
                else ("稿型（有效篇数）" if i == 0 else "材料载体（有效篇数）"),
                "总分／16" if not j else "维度分／4",
                xt,
                range(0, 17, 4) if not j else range(5),
            )
            if not j:
                s.rect(a.x0 + 1, a.Y(9), a.w - 1, a.Y(7) - a.Y(9), "#fbefcf")
            for k, group in enumerate(groups):
                vals = np.array([p.score if not j else p.vec[j - 1] for p in group])
                if not len(vals):
                    continue
                q, m, b = np.quantile(vals, [0.25, 0.5, 0.75])
                lo = vals[vals >= q - 1.5 * (b - q)].min()
                hi = vals[vals <= b + 1.5 * (b - q)].max()
                a.line(k, lo, k, hi, color=INK, width=1.3)
                for v in (lo, hi):
                    a.line(k - 0.12, v, k + 0.12, v, color=INK)
                s.rect(
                    a.X(k - 0.23),
                    a.Y(b),
                    a.X(k + 0.23) - a.X(k - 0.23),
                    a.Y(q) - a.Y(b),
                    blend("#ffffff", PAL[k], 0.20),
                    INK,
                )
                for p, v in zip(group, vals):
                    a.dot(
                        k + rng.uniform(-0.29, 0.29),
                        v,
                        color=PAL[k],
                        r=2.45,
                        alpha=0.48,
                        tip=f"{p.id}　{num(v)}",
                        pid=p.id,
                    )
                a.line(k - 0.24, m, k + 0.24, m, color=INK, width=2.6)
    return s


def curve_fig(curves):
    s, boxes = grid(
        "图 1C　跨过门槛后，样本中有多少篇录用或进入高分区",
        "每个门槛重新计分母；阴影为逐点 Wilson 95% 区间。横轴为总分下限或允许硬伤上限。悬停可看分子和分母。",
        8,
    )
    for b, c in zip(boxes, curves):
        rows, _ = c["result"]
        hard = c["attr"] == "hard"
        x = [r[0] for r in rows]
        y = [r[2] / r[1] for r in rows]
        a = Panel(
            s,
            b,
            f"{c['name']}  ·  n={c['n']} 篇",
            (-0.18, 4.18) if hard else limits(x, 0.04),
            (-0.025, 1.025),
            "四个维度均分 <2 的个数 ≤ x" if hard else "有效轮总分均值 ≥ x",
            "达标子样本中的占比",
            range(5) if hard else None,
            [(v, str(round(100 * v)) + "%") for v in np.arange(0, 1.01, 0.25)],
        )

        def stair(ys):
            coords = [(a.X(x[0]), a.Y(ys[0]))]
            for j in range(1, len(x)):
                # A threshold falls out just above its value for >=; enters at that value for <=.
                step = x[j] if hard else x[j - 1]
                coords.extend(
                    [(a.X(step), a.Y(ys[j - 1])), (a.X(step), a.Y(ys[j])), (a.X(x[j]), a.Y(ys[j]))]
                )
            return coords

        s.path(
            stair([r[3][0] for r in rows]) + stair([r[3][1] for r in rows])[::-1],
            PAL[0],
            area=True,
            opacity=0.14,
        )
        s.path(stair(y), PAL[0], 2)
        for (v, n, h, _), u in zip(rows, y):
            a.dot(v, u, color=PAL[0], r=3, tip=f"门槛 {num(v)}，{h}/{n} 篇（{u:.1%}）")
    return s


def human_fig(data, standard):
    ps, x, y, zx, zy = data
    if standard:
        x, y = zx, zy
    labels = ("总分", *DNAME, "<2 硬伤数")
    title = "按届次分别标准化" if standard else "原始分数"
    s, boxes = grid(
        "图 1D　引言评分与人类早期均分 · " + title,
        f"n={len(ps)}/200 篇，三轮齐备且人类评分已核实。圆点为论文，线为按横轴五等分位切箱后的均值，同值不拆箱。",
        6,
    )
    for j, lab in enumerate(labels):
        v = x[:, j]
        a = Panel(
            s,
            boxes[j],
            f"{lab}　 Pearson {corr(v, y):.2f}　Spearman {corr(v, y, True):.2f}",
            limits(v),
            limits(y),
            lab + ("（届内 z 分）" if standard else "（原始量尺）"),
            "早期均分（届内 z 分）" if standard else "早期审稿均分",
        )
        for i, (val, u) in enumerate(zip(v, y)):
            a.dot(
                val,
                u,
                color=PAL[ED.index(ps[i].edition)],
                r=3,
                alpha=0.48,
                tip=f"{ps[i].id}　{ps[i].edition}　({val:.2f}, {u:.2f})",
                pid=ps[i].id,
            )
        splits = np.unique(np.quantile(v, [0.2, 0.4, 0.6, 0.8]))
        groups = np.searchsorted(splits, v, side="left")
        bins = [
            (v[groups == g].mean(), y[groups == g].mean(), (groups == g).sum())
            for g in np.unique(groups)
        ]
        a.curve([r[0] for r in bins], [r[1] for r in bins], INK, 2.6)
        for xx, yy, n in bins:
            a.dot(xx, yy, color=INK, r=4.9, tip=f"箱均值 · n={n}")
    for i, e in enumerate(ED):
        s.dot(40 + 183 * i, 86, PAL[i], 4)
        s.text(50 + 183 * i, 90, e, 12, MUTED)
    return s


def corr_fig(d):
    c, it = d["clusters"]["联合"], d["items"]
    s = SVG(
        1050,
        790,
        "图 2A　四个判断维度与十六个核查项的共变结构",
        f"V1 使用 {len(c['ps'])} 篇有效均值。V2 每篇取首个有效轮（n={len(it['ps'])}/60），计算二元 Phi。灰色为零方差，系数无定义。",
    )
    v1 = np.corrcoef(c["x"].T)
    vo, _ = hierarchy(1 - v1)
    names = [SHORT[j] for j in vo]
    matrix(
        s,
        120,
        190,
        v1[np.ix_(vo, vo)],
        names,
        names,
        (60, 42),
        "V1 · Pearson",
        lambda v: f"{v:.2f}",
        True,
    )
    s.text(40, 430, "由绿至白至橙分别表示正相关、接近零、负相关。", 13, MUTED)
    s.text(40, 456, "两图均用 1−相关系数作平均连接聚类，", 13, MUTED)
    s.text(40, 478, "恒定项排在末尾。近零相关也可能来自稀少通过。", 13, MUTED)
    ix = it["order"]
    matrix(
        s,
        465,
        190,
        it["mat"][np.ix_(ix, ix)],
        [ITEMS[i] for i in ix],
        [ITEMS[i] for i in ix],
        (34, 33),
        "V2 · 同时通过或同时不通过的程度",
        lambda v: f"{v:.1f}",
        True,
        10,
    )
    return s


def pca_fig(d, v2):
    c = d["items"] if v2 else d["clusters"]["联合"]
    p = c["pca"]
    lab = ITEMS if v2 else SHORT
    n = len(c["ps"])
    size = len(p["ratio"])
    s = SVG(
        1080,
        720 if v2 else 472,
        "图 2B　主成分方差与变量载荷 · " + ("V2 核查项" if v2 else "V1 四维"),
        f"n={n} 篇。变量先标准化，常数不参与。蓝绿柱为实测，橙线为独立打乱每列 250 次的第 95 百分位。",
    )
    a = Panel(
        s,
        (12, 114, 530, 345),
        "各主成分解释的方差",
        (0.3, size + 0.7),
        (0, max(0.35, p["ratio"].max() * 1.13)),
        "主成分序号",
        "方差占比",
        range(1, size + 1),
    )
    for j, v in enumerate(p["ratio"], 1):
        s.rect(
            a.X(j - 0.33),
            a.Y(v),
            a.X(j + 0.33) - a.X(j - 0.33),
            a.Y(0) - a.Y(v),
            PAL[0],
            tip=f"PC{j}　{v:.1%}",
        )
    a.curve(range(1, size + 1), p["null"] / size, PAL[1], 2.5)
    k = min(size, 5)
    matrix(
        s,
        643,
        180,
        p["loads"][:, :k],
        lab,
        [f"PC{i + 1}" for i in range(k)],
        (73, 29 if v2 else 46),
        "变量与成分的相关载荷",
        lambda v: f"{v:.2f}",
        True,
    )
    s.text(40, 455, "橙线以上的成分值得进一步检验；载荷符号只表示方向。", 13, MUTED)
    return s


def clusters_fig(d):
    s, boxes = grid(
        "图 3A　自然聚类在二维投影与四维原量尺上的位置",
        "左图为各样本内的 PCA，形状为档次，颜色为簇，重叠点略作错位。右图为簇内四维均分，色标括号内为篇数。",
        6,
        cell=(535, 325),
        top=126,
    )
    for j, t in enumerate(TIERS):
        s.dot(39 + 119 * j, 94, INK, 5, shape=j)
        s.text(50 + 119 * j, 99, NAME[t], 12, MUTED)
    rng = np.random.default_rng(SEED)
    for i, pop in enumerate(POP):
        c = d["clusters"][pop]
        fit = c["best"]
        pc = c["pca"]["pcs"]
        rs = c["pca"]["ratio"]
        a = Panel(
            s,
            boxes[2 * i],
            f"{pop} · n={len(pc)} · {fit['method']} · k={fit['k']}",
            limits(pc[:, 0]),
            limits(pc[:, 1]),
            f"PC1（{rs[0]:.0%}）",
            f"PC2（{rs[1]:.0%}）",
        )
        for (x, y), p, cluster in zip(pc[:, :2], c["ps"], fit["lab"]):
            a.dot(
                x + rng.uniform(-0.023, 0.023),
                y + rng.uniform(-0.023, 0.023),
                color=PAL[cluster],
                shape=TIERS.index(p.tier),
                r=4.6,
                tip=f"{p.id}　{NAME[p.tier]}　簇 {cluster + 1}　PC ({x:.2f}, {y:.2f})",
                pid=p.id,
            )
        b = Panel(
            s,
            boxes[2 * i + 1],
            f"簇中心 · 轮廓系数 {fit['sil']:.3f}",
            (-0.55, 3.55),
            (0, 3.5),
            "引言评分维度",
            "簇内均分／4",
            list(enumerate(SHORT)),
            range(4),
        )
        for k, center in enumerate(fit["centers"]):
            w = 0.78 / fit["k"]
            for j, h in enumerate(center):
                x = j - 0.39 + k * w
                s.rect(
                    b.X(x),
                    b.Y(h),
                    b.X(x + w) - b.X(x) - 0.5,
                    b.Y(0) - b.Y(h),
                    PAL[k],
                    tip=f"簇 {k + 1} · {SHORT[j]} {h:.2f}",
                )
            xx = boxes[2 * i + 1][0] + 88 + k * 79
            s.dot(xx, boxes[2 * i + 1][1] + b.h + 91, PAL[k], 4)
            s.text(xx + 7, boxes[2 * i + 1][1] + b.h + 95, f"{k + 1} ({fit['sizes'][k]})", 10, MUTED)
        b.line(-0.5, 2, 3.5, 2, color=INK, width=1, dash="4 4")
    return s


def bicol_fig(d, ps):
    it = d["items"]
    colors = it["order"]
    rows = [(it["ps"][i], it["avg"][i]) for i in it["rows"]] + [
        (p, np.full(16, np.nan)) for p in ps if p.v2 and not p.vgood
    ]
    s = SVG(
        1040,
        210 + len(rows) * 20,
        "图 3B　论文与核查项的双向聚类",
        f"n={len(rows)} 篇。有效 {len(it['ps'])} 篇按可用轮均值的曼哈顿距离平均连接，缺测置底。列沿用图 2A 顺序。每行一篇。",
    )
    for k, (val, txt) in enumerate(
        [(0, "均未通过"), (0.5, "两轮分歧"), (1, "均通过"), (np.nan, "缺测")]
    ):
        s.rect(34 + 155 * k, 82, 18, 14, fill(val), "#cad0cc")
        s.text(60 + 155 * k, 94, txt)
    for x, t in [(24, "盲号（前缀）"), (143, "实测档"), (207, "V1 均值¹")]:
        s.text(x, 150, t, 12, MUTED)
    for j, ix in enumerate(colors):
        s.text(315 + 43 * j, 151, ITEMS[ix], 12, MUTED, rot=-38)
    for i, (p, v) in enumerate(rows):
        y = 163 + i * 20
        s.text(24, y + 14, p.id[:12], 12)
        s.text(143, y + 14, NAME[p.tier], 12)
        pair = [
            r["total"] for slot, r in p.runs.items() if slot in ("r1", "r2") and r["status"] == "valid"
        ]
        s.text(215, y + 14, num(round(np.mean(pair), 2)) if pair else "—", 12)
        for j, k in enumerate(colors):
            s.rect(
                298 + j * 43,
                y,
                42,
                19,
                fill(v[k]),
                tip=f"{p.id} · {ITEMS[k]} · {num(v[k]) if np.isfinite(v[k]) else '缺测'}",
            )
    s.text(
        25,
        s.h - 14,
        "¹ 仅用同批 V1 的 r1、r2 可用轮。半色格表示一次通过、一次未通过，永远缺测的轮次未计成 0。",
        12,
        MUTED,
    )
    return s


def noise_fig(ps):
    ps = [p for p in ps if len(p.good) >= 2]
    s, boxes = grid(
        "图 4A　每篇引言的平均得分与重测波动",
        f"n={len(ps)} 篇有至少两轮。横轴为有效轮均值；上排为极差，下排为篇内样本标准差。颜色区分稿型或载体。",
        4,
        top=124,
    )
    for j, ks in enumerate((TYPES, CARRIERS)):
        for k, v in enumerate(ks):
            x = 38 + 535 * j + 116 * k
            s.dot(x, 96, PAL[k], 4)
            s.text(x + 7, 100, NAME[v], 12, MUTED)
    for i, v in enumerate(("spread", "sd")):
        for j, (key, ks) in enumerate((("type", TYPES), ("carrier", CARRIERS))):
            ys = [getattr(p, v) for p in ps]
            xl = [p.score for p in ps]
            a = Panel(
                s,
                boxes[2 * i + j],
                ("按稿型" if j == 0 else "按载体") + f"　Spearman {corr(xl, ys, True):.2f}",
                limits(xl),
                limits(ys),
                "有效轮均值总分",
                "重测极差" if not i else "篇内 SD",
            )
            for p, x, y in zip(ps, xl, ys):
                a.dot(
                    x,
                    y,
                    color=PAL[ks.index(getattr(p, key))],
                    r=3.8,
                    alpha=0.53,
                    tip=f"{p.id} · {NAME[getattr(p, key)]} · ({x:.2f}, {y:.2f})",
                    pid=p.id,
                )
    return s


def trans_fig(t, all_pairs):
    mode = "所有有效轮对" if all_pairs else "第一轮到第二轮"
    s = SVG(
        1080,
        1010,
        "图 4B　四维半分档的转移概率 · " + mode,
        f"n={t['n']} 篇、{t['pairs']} 对。纵轴为较早轮，横轴为较晚轮；格内为给定起始分的行百分数。灰色表示该行没有起始观测。",
    )
    for j, m in enumerate(t["counts"]):
        den = m.sum(1)
        prob = np.divide(m, den[:, None], out=np.full((9, 9), np.nan), where=den[:, None] > 0)
        x, y = 110 + 523 * (j % 2), 185 + 452 * (j // 2)
        labs = [num(i / 2) for i in range(9)]
        matrix(
            s,
            x,
            y,
            prob,
            [f"{level} (n={n})" for level, n in zip(labs, den)],
            labs,
            (42, 33),
            DNAME[j],
            lambda v: str(round(v * 100)),
            False,
            11,
        )
        s.text(x + 175, y + 328, "较晚轮次的判档（0–4）", 12, MUTED, "middle")
        s.text(x - 81, y + 150, "较早轮次的判档", 12, MUTED, "middle", rot=-90)
    return s


def evidence_fig(d):
    frozen, cov, _ = d["evidence"]
    s, boxes = grid(
        "图 4C　同证据重判、换包与自由评分的波动",
        "冻结试验每篇两套证据、每套判两次。后四图用第一轮到第二轮的绝对总分差，使 2 轮与 3 轮论文具有相同观察机会。",
        6,
        cell=(535, 275),
    )
    valid = [(p, a, b) for p, a, b, _ in frozen if np.isfinite(a + b)]
    a = Panel(
        s,
        boxes[0],
        f"冻结拆解　n={len(valid)}/{len(frozen)} 篇",
        limits([v[1] for v in valid]),
        limits([v[2] for v in valid]),
        "两套包各自两次重判绝对差的均值",
        "两套包重判均值之差的绝对值",
    )
    for p, x, y in valid:
        a.dot(x, y, color=PAL[TYPES.index(p.type)], r=4, tip=f"{p.id}　{x:.2f} / {y:.2f}")
    bb = boxes[1]
    s.text(bb[0] + 30, bb[1] + 33, "同包重判与换包差的读法", 17, bold=True)
    for k, t in enumerate(
        (
            "一套包内的差反映给定证据后的判档变化。",
            "换包差中仍含有限重判造成的噪声。",
            "两轴上同值的论文会叠在一起，每篇数值见下表。",
            "后四图分别按可配对的数据取样，图头给出分母。",
        )
    ):
        s.text(bb[0] + 30, bb[1] + 74 + 31 * k, t, 13, MUTED)
    for k, lab in enumerate(
        ("引言词数（英数词）", "引言切块数", "四维选句 Jaccard 均值", "V2 范围限定数（可用轮均值）")
    ):
        rows = [(p, c[k], dy) for p, dy, c in cov if np.isfinite(dy + c[k])]
        x = [v[1] for v in rows]
        y = [v[2] for v in rows]
        a = Panel(
            s,
            boxes[k + 2],
            f"n={len(y)}　Pearson {corr(x, y):.2f}　Spearman {corr(x, y, True):.2f}",
            limits(x),
            limits(y),
            lab,
            "自由评分两轮绝对差",
        )
        for p, xx, yy in rows:
            a.dot(xx, yy, color=PAL[0], alpha=0.45, tip=f"{p.id}　({xx:.2f}, {yy:.2f})")
    return s


def miss_groups(ps):
    sc = subset(ps, "screen")
    cc = subset(ps, "ccf_dev")
    v2 = [p for p in ps if p.v2]

    def rec(p):
        return any(r["status"] == "recognized" for r in p.runs.values())

    def red(p):
        return any(r.get("redaction") for r in p.runs.values())

    plans = [
        ("认出弃权 · 届次", sc, "edition", ED, rec),
        ("认出弃权 · 结果档次", sc, "tier", TIERS[:4], rec),
        ("认出弃权 · 输入载体", sc, "carrier", CARRIERS[:3], rec),
        ("CCF 脱敏引文失败 · 分区", cc, "tier", TIERS[4:], red),
        ("CCF 脱敏引文失败 · 稿型", cc, "type", TYPES, red),
    ]
    rows = []
    for title, pp, key, ks, pred in plans:
        rows.append(
            (
                title,
                [
                    (
                        NAME.get(k, k),
                        sum(pred(p) for p in pp if getattr(p, key) == k),
                        sum(getattr(p, key) == k for p in pp),
                    )
                    for k in ks
                ],
            )
        )
    by = []
    for lab, kind in (("V1", "runs"), ("V2", "v2")):
        slots = [getattr(p, kind)[s] for p in v2 for s in ("r1", "r2")]
        for status in ("recognized", "citation_or_schema_fail"):
            by.append(
                (
                    lab + ("认出" if status == "recognized" else "引文"),
                    sum(r["status"] == status for r in slots),
                    len(slots),
                )
            )
    return rows + [("Stage 2A 同篇配对 · 按槽位", by)]


def miss_fig(ps):
    rows = miss_groups(ps)
    s, boxes = grid(
        "图 5　缺测集中在哪些论文与评分槽位",
        "前五图按论文计，只要任一轮发生即记 1 篇。末图按登记槽位计。柱顶为事件数／登记数，分层之间不累加。",
        6,
    )
    for box, (lab, cells) in zip(boxes, rows):
        ymax = max([n / t for _, n, t in cells] + [0.1])
        a = Panel(
            s,
            box,
            lab,
            (-0.55, len(cells) - 0.45),
            (0, min(1, ymax * 1.3)),
            "登记分层",
            "事件发生率",
            [(i, v[0]) for i, v in enumerate(cells)],
        )
        for j, (_, n, t) in enumerate(cells):
            s.rect(
                a.X(j - 0.24),
                a.Y(n / t),
                a.X(j + 0.24) - a.X(j - 0.24),
                a.Y(0) - a.Y(n / t),
                PAL[1] if "认出" in lab else PAL[0],
            )
            s.text(a.X(j), a.Y(n / t) - 7, f"{n}/{t}", 12, INK, "middle")
    return s


def make(ps, d, out):
    figs = {
        "1A": boxplots(ps, True),
        "1B": boxplots(ps, False),
        "1C": curve_fig(d["curves"]),
        "1D-raw": human_fig(d["human"], False),
        "1D-z": human_fig(d["human"], True),
        "2A": corr_fig(d),
        "2B-v1": pca_fig(d, False),
        "2B-v2": pca_fig(d, True),
        "3A": clusters_fig(d),
        "3B": bicol_fig(d, ps),
        "4A": noise_fig(ps),
        "4B-r12": trans_fig(d["trans"][0], False),
        "4B-all": trans_fig(d["trans"][1], True),
        "4C": evidence_fig(d),
        "5": miss_fig(ps),
    }
    for k, v in figs.items():
        v.save(out / (k + ".svg"))
    return {k: v.title for k, v in figs.items()}
