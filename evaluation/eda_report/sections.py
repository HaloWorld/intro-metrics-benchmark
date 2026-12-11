"""Statistical tables and interpretations. Missing values remain visible in denominators."""

from collections import Counter
from itertools import combinations

import numpy as np

from .analysis import cluster_name, subset
from .data import case_notes
from .data import CARRIERS, ED, ICLR, ITEMS, NAME, POP, SHORT, TIERS, TYPES
from .stats import SEED, corr, indicators, residual


def f(v, places=2):
    return f"{v:.{places}f}" if np.isfinite(v) else "—"


def pct(v):
    return f"{v:.1%}" if np.isfinite(v) else "—"


def prop(n, total):
    return f"{n}/{total} · {n / total:.0%}" if total else "—"


def interval(v, form=f):
    return " – ".join(form(x) for x in v)


def band(v):
    return "<6.5" if v < 6.5 else "6.5–<7" if v < 7 else "7–<8.5" if v < 8.5 else "≥8.5"


def adjusted_factor(ps, attr, target, control):
    # Freedman–Lane residual permutation, restricted within edition/corpus and tier.
    y = np.array([target(p) for p in ps])
    g = [p.corpus + "/" + p.edition + "/" + p.tier for p in ps]
    cells = [np.where(np.array(g) == k)[0] for k in sorted(set(g))]
    x = np.column_stack((np.ones(len(y)), indicators(g), indicators([getattr(p, control) for p in ps])))
    full = np.column_stack((x, indicators([getattr(p, attr) for p in ps])))
    q = np.linalg.svd(x, full_matrices=False)[0][:, : np.linalg.matrix_rank(x)]
    q2 = np.linalg.svd(full, full_matrices=False)[0][:, : np.linalg.matrix_rank(full)]
    added = q2.shape[1] - q.shape[1]
    e = y - q @ (q.T @ y)
    delta = float(np.sum((q2.T @ e) ** 2))
    rng = np.random.default_rng(SEED)
    boot = np.tile(e[:, None], (1, 499))
    for c in cells:
        boot[c] = rng.permuted(boot[c], axis=0)
    null = np.sum((q2.T @ boot) ** 2, axis=0) - np.sum((q.T @ boot) ** 2, axis=0)
    return added, delta / np.sum(e**2), (1 + sum(null >= delta - 1e-12)) / 500


def intro(doc, ps, d):
    valid = [p for p in ps if p.good]
    crowded = sum(7 <= p.score <= 9 for p in valid)
    doc.p(
        f"{len(ps)} 篇登记引言中，{len(valid)} 篇至少取得一轮 V1 分数，{crowded} 篇的有效轮均分落在 7–9 分（{crowded / len(valid):.1%}，含两端）。这段分数同时覆盖录用和拒稿。现有结果支持定位哪些维度需要补证，无法给出一条可以保证录用的投稿线。"
    )
    doc.p(
        "四个维度的联合聚类得到五种画像，最大一簇有 163 篇，四维都围绕 2 分。同届录拒五折预测中，总分、仅用簇、两者合用的 AUC 分别为 0.644、0.606、0.637。聚类最清楚的用途是把证据不足和机制解释不足分开。"
    )
    doc.p(
        "三轮齐备的 175 篇中，V1 总分与人类早期均分的届内标准化 Pearson 相关为 0.33。Oral 的认出弃权率高于 Poster，弃权轮缺失的分数使偏差的方向仍然不确定。V2 的范围匹配项有 93.9% 未通过，现有数据无法把这些未通过逐一判定为错杀。"
    )
    rows = []
    for pop in ("screen", "ccf_dev"):
        pp = subset(ps, pop)
        rr = [r for p in pp for r in p.runs.values()]
        rows.append(
            (
                NAME[pop],
                len(pp),
                len(rr),
                sum(r["status"] == "valid" for r in rr),
                sum(bool(p.good) for p in pp),
                sum(len(p.good) == len(p.runs) for p in pp),
            )
        )
    vv = [p for p in ps if p.v2]
    rr = [r for p in vv for r in p.v2.values()]
    rows.append(
        (
            "V2 配对样本（嵌套于上两组）",
            len(vv),
            len(rr),
            sum(r["status"] == "valid" for r in rr),
            sum(bool(p.vgood) for p in vv),
            sum(len(p.vgood) == 2 for p in vv),
        )
    )
    doc.table(("数据", "登记篇", "登记槽", "有效槽", "≥1 轮有效篇", "全部轮有效篇"), rows)
    doc.p(
        "除特别说明，分析单位为篇。V1 总分直接取可用轮原始总分的均值，范围 0–16。四维分别在同一批有效轮上求均值；硬伤数为四个维度均值中严格低于 2 的个数。缺测既不计零也不补分。人类每条评审先核对身份与版本，再等权求篇均。论文档次是外部结果；CCF 是发表场所分区。"
    )


def distributions(doc, ps, d, a):
    doc.section("m1", "一　分布、达标门槛与人类评审")
    good = [p for p in ps if p.good]
    doc.fig("1A")
    rows = []
    for t in TIERS:
        group = [p for p in ps if p.tier == t]
        pp = [p for p in group if p.good]
        scores = [p.score for p in pp]
        q = np.quantile(scores, [0.25, 0.5, 0.75])
        rows.append(
            (
                NAME[t],
                f"{len(pp)}/{len(group)}",
                interval((min(scores), max(scores))),
                f(q[1]),
                interval(q[[0, 2]]),
                prop(sum(7 <= v <= 9 for v in scores), len(pp)),
                prop(sum(p.hard == 0 for p in pp), len(pp)),
            )
        )
    doc.table(
        ("档次", "有效／登记", "总分范围", "中位数", "四分位区间", "7–9 分（含端点）", "四维均达 2"),
        rows,
    )
    doc.p(
        "档次表中的四分位区间可直接比较重叠。把会议和 CCF 合并仅用于描述四维几何；预测录用率只用同时收有录用稿与拒稿的届次。"
    )
    doc.fig("1B")
    rows = []
    for pop in ("screen", "ccf_dev"):
        for key, vals in (("type", TYPES), ("carrier", CARRIERS)):
            for lab in vals:
                pp = [p for p in subset(ps, pop) if getattr(p, key) == lab]
                if not pp:
                    continue
                v = [p.score for p in pp if p.good]
                rows.append(
                    (
                        NAME[pop],
                        NAME[lab],
                        f"{len(v)}/{len(pp)}",
                        f(np.mean(v)),
                        f(np.median(v)),
                        interval(np.quantile(v, [0.25, 0.75])),
                    )
                )
    doc.table(
        ("样本", "稿型／载体", "有效／登记", "篇均", "中位数", "四分位区间"),
        rows,
        "分语料观察稿型与载体",
        True,
    )
    for key, other, name in (("type", "carrier", "稿型"), ("carrier", "type", "载体")):
        df, r, p = adjusted_factor(good, key, lambda p: p.score, other)
        doc.p(
            f"控制语料×届次×档次及另一分层变量后，{name}可辨识的额外自由度为 {df}，解释剩余总分方差 {pct(r)}，层内残差置换 p={f(p, 3)}（499 次）。"
        )
    doc.p(
        "两套样本中理论稿中位数都超过 8 分，CCF 的实证稿为 6.25 分、资源稿为 5 分。层内比较仍有稿型差异，值得在同一贡献强度下做专门核查。"
    )
    doc.p(
        "CCF 全部来自 PDF 提取文本，因此这个载体与 CCF 来源无法拆开。稿型标注也来自两个不同编目过程。以上比较不能识别把同篇论文改换稿型或载体后的效果。"
    )
    ref = []
    for lab, vals in a["grades"].items():
        vals = np.sum(vals, axis=1)
        ref.append(
            (
                {"accepted": "历史录用", "rejected": "历史拒稿"}.get(lab, NAME.get(lab, lab)),
                len(vals),
                f(np.median(vals)),
                interval(np.quantile(vals, [0.25, 0.75])),
                pct(np.mean((vals >= 7) & (vals <= 9))),
            )
        )
    doc.table(
        ("历史参考组", "历史篇数", "总分中位数", "四分位区间", "7–9 分"),
        ref,
        "445 篇历史参考线（单独计数）",
        True,
    )
    doc.p("历史参考只有分组四维记录，缺少本次逐篇关联依据；445 条记录仅作为冻结量尺的参照分布。")
    doc.fig("1C")
    doc.p(
        "累计曲线回答“要求均分至少 x，或最多允许 x 个硬伤时，留下的样本中有多少达标”。ICLR-2022 和 NeurIPS-2022 在 screen 中只含录用稿。按档次抽样改变了录用基率，图中比例只适用于这份样本，不能当作真实投稿概率。"
    )
    rows = []
    for c in d["curves"]:
        pts, best = c["result"]
        lab = "均分 ≥" if c["attr"] == "score" else "硬伤 ≤"
        if best:
            cut, n, other, gap, share = best
            row = next(r for r in pts if r[0] == cut)
            rows.append(
                (
                    c["name"],
                    lab + " " + f(cut, 2),
                    prop(row[2], n),
                    prop(sum(c["y"]) - row[2], other),
                    f(100 * gap, 1),
                    pct(share),
                )
            )
        else:
            rows.append((c["name"], lab, "两侧各 8 篇不足", "—", "—", "—"))
    doc.table(
        ("实测结果", "差值最大门槛", "达标侧占比", "其余占比", "差（百分点）", "重抽仍选同门槛"), rows
    )
    doc.p(
        "对观测到的全部门槛，要求两侧至少各 8 篇，选择达标侧占比减其余侧占比最大的点。500 次篇级重抽重复选择。门槛由同一批结果挑出，差值会偏乐观；2025 届样本量不足。各届与不同目标给出不同门槛，不能据此冻结统一投稿底线。"
    )
    rows = []
    for c in d["curves"][::2]:
        cells = []
        for b in ("<6.5", "6.5–<7", "7–<8.5", "≥8.5"):
            vals = [u for p, u in zip(c["ps"], c["y"]) if band(p.score) == b]
            cells.append(prop(sum(vals), len(vals)))
        rows.append((c["name"], *cells))
    doc.table(
        ("不重叠分数带", "<6.5", "6.5–<7", "7–<8.5", "≥8.5"), rows, "互斥分箱中的实际录用或分区占比"
    )
    doc.fig("1D-raw")
    doc.fig("1D-z")
    pp, x, y, zx, zy = d["human"]
    rows = []
    for j, lab in enumerate(("总分", *SHORT, "<2 硬伤数")):
        rows.append(
            (
                lab,
                len(y),
                f(corr(x[:, j], y), 3),
                f(corr(x[:, j], y, True), 3),
                f(corr(zx[:, j], zy), 3),
                f(corr(zx[:, j], zy, True), 3),
            )
        )
    doc.table(
        ("V1 指标", "篇数", "原始 Pearson", "原始 Spearman", "届内 z 后 Pearson", "届内 z 后 Spearman"),
        rows,
    )
    rows = []
    for ed in ED:
        idx = np.array([p.edition == ed for p in pp])
        sc = [p for p in ps if p.edition == ed]
        rows.append(
            (
                ed,
                len(sc),
                sum(len(p.notes) for p in sc),
                int(idx.sum()),
                f(y[idx].mean()),
                f(corr(x[idx, 0], y[idx], True)),
            )
        )
    doc.table(("届次", "白名单篇", "核实评语", "三轮有效篇", "有效篇人类均分", "总分 Spearman"), rows)
    labels = np.array([band(v) for v in x[:, 0]])
    ed = [p.edition for p in pp]
    base = residual(y, indicators(ed))
    final = residual(y, np.column_stack((indicators(ed), indicators(labels))))
    doc.p(
        f"原始均分先在同届三轮齐备篇内做 z 标准化，两轴分别处理。各届给分宽严不同，届内结果更适合比较。"
        f"按图 1C 的四个固定分数带，在届次已解释的基础上又解释人类均分剩余方差 {pct(1 - np.var(final) / np.var(base))}（样本内）。"
    )
    doc.table(
        ("V1 分数带", "篇数", "人类均分", "人类均分四分位区间", "人类届内 z 均值"),
        [
            (
                b,
                int((labels == b).sum()),
                f(y[labels == b].mean()),
                interval(np.quantile(y[labels == b], [0.25, 0.75])),
                f(zy[labels == b].mean()),
            )
            for b in ("<6.5", "6.5–<7", "7–<8.5", "≥8.5")
        ],
    )
    sc = [p for p in subset(good, "screen") if np.isfinite(p.human)]
    doc.p(
        f"覆盖敏感性：放宽至至少一轮的 {len(sc)} 篇，总分与人类均分的原始 Spearman 为 {f(corr([p.score for p in sc], [p.human for p in sc], True))}。每篇的一轮与三轮均值精度不同。"
    )


def structure(doc, d, aux):
    doc.section("m2", "二　四维与十六项的独立信息")
    doc.fig("2A")
    it = d["items"]
    mat = it["mat"]
    ip = [
        (mat[i, j], ITEMS[i], ITEMS[j]) for i, j in combinations(range(16), 2) if np.isfinite(mat[i, j])
    ]
    hi = sorted(ip, reverse=True)[:4]
    lo = sorted(ip, key=lambda v: abs(v[0]))[:4]
    vmat = np.corrcoef(d["clusters"]["联合"]["x"].T)
    vv = sorted((vmat[i, j], SHORT[i], SHORT[j]) for i, j in combinations(range(4), 2))
    doc.p(
        f"V1 相关最强为 {vv[-1][1]} 与 {vv[-1][2]}（r={f(vv[-1][0])}），最弱为 {vv[0][1]} 与 {vv[0][2]}（r={f(vv[0][0])}）。"
        "V2 的 Phi 必须来自布尔值，这里预先取 r1，r1 缺测才取 r2；每篇只有一票。两轮均值只用于通过率和双聚类画像。"
    )
    doc.table(
        ("V2 项对", "Phi", "读法"),
        [(x + " × " + y, f(v, 3), "相伴较强") for v, x, y in hi]
        + [(x + " × " + y, f(v, 3), "观测关联接近零") for v, x, y in lo],
    )
    doc.p(
        "零相关无法证明统计独立，尤其在 57 篇及高度偏斜的布尔项上。三项在全部有效轮均通过，不能估计 Phi 或标准化载荷。"
    )
    doc.fig("2B-v1")
    doc.fig("2B-v2")
    rows = []
    for name, pc in (("V1", d["clusters"]["联合"]["pca"]), ("V2", it["pca"])):
        keep = pc["eig"] > pc["null"]
        rows.append(
            (
                name,
                int(pc["active"].sum()),
                pct(pc["ratio"][0]),
                pct(sum(pc["ratio"][:2])),
                pct(sum(pc["ratio"][:3])),
                "、".join("PC" + str(j + 1) for j in np.flatnonzero(keep)) or "无",
            )
        )
    doc.table(("量表", "有变异变量", "PC1", "前二累计", "前三累计", "超过置换 95% 线"), rows)
    pc = it["pca"]
    doc.table(
        ("V2 项", *[f"PC{j + 1}" for j in range(len(pc["ratio"]))]),
        [(item, *[f(v) for v in row]) for item, row in zip(ITEMS, pc["loads"])],
        "V2 所有非零主成分载荷",
        True,
    )
    doc.p(
        "平行分析的参照保留每个变量的边际分布，独立打乱论文位置。它提示可重复研究的共同变化方向。样本小、条目稀疏以及评分锚点都会影响成分数，主成分本身不代表已识别的心理因子。"
    )
    rows = []
    for title, (n, stats) in d["inc"].items():
        for dim, (r, gain) in zip(SHORT, stats):
            rows.append((title, n, dim, f(r, 3), pct(gain)))
    doc.table(
        ("外部指标", "有效篇", "单独考察", "偏相关", "额外解释总方差 ΔR²"), rows, "控制其余三维后的增量"
    )
    doc.p(
        "同届录用只在 ICLR-2023/25 估计，以录用=1、拒稿=0 作线性概率偏相关，并控制届次。CCF 将分区和各维转为中秩，再控制另外三维。人类均分与各维先做届内 z 标准化，再控制另外三维及届次。ΔR² 是同样本的嵌套线性拟合差，无调参和显著性筛选。"
    )
    doc.p(
        "④ 下游影响对录用和人类均分的条件相关最大；CCF 中以② 机制更强。多数单维独立增加的解释量只有几个百分点。依据一种外部指标调整权重，可能会牺牲另一种指标。"
    )
    di = aux["summary"]["item_diagnostics"]
    rows = []
    for k in ITEMS:
        v = di[k]
        eff = v["screen_auc"]["mean"]["auc"]
        rows.append(
            (
                k,
                aux["items"][k]["name"],
                pct(v["pass"]["estimate"]),
                pct(v["flip"]["estimate"]),
                f(v["screen_gap"]["estimate"]),
                f(v["ccf_dev_gap"]["estimate"]),
                f(eff["estimate"]),
                interval(eff["ci95"]),
            )
        )
    doc.table(
        (
            "项",
            "核查内容",
            "通过率",
            "重测翻转",
            "录用−拒稿率差",
            "A/B−C/外率差",
            "同届单轮平均 AUC",
            "95% 区间",
        ),
        rows,
        "16 项逐项对照",
    )
    doc.p(
        "通过率先按篇平均可用轮（57 篇），翻转率限两轮齐备的 52 篇；AUC 和区间取冻结 Stage 2A 汇总中的两次单轮指标平均及分层论文自举。各条目并行探索，未校正多重比较。"
    )


def clustering(doc, ps, d, aux):
    doc.section("m3", "三　论文自然聚类与原型")
    doc.fig("3A")
    doc.p(
        "只用四维篇均分做聚类，每个分析样本单独标准化。Ward 最小化类内平方和增量；K-means++ 每个 k 做 16 次初始化，保留类内平方和最小解。各在 k=3–6 上比较欧氏轮廓系数，取最大值，单点簇的轮廓值为 0。外部结果和人类评分只在形成簇后才用于描述。"
    )
    fits = []
    for pop in POP:
        c = d["clusters"][pop]
        for m in c["fits"]:
            fits.append(
                (
                    pop,
                    m["method"],
                    m["k"],
                    f(m["sil"], 3),
                    " / ".join(str(n) for n in m["sizes"]),
                    "选中" if m is c["best"] else "",
                )
            )
    doc.table(
        ("样本", "算法", "k", "轮廓系数", "簇大小（按原分总和排序）", "选择"),
        fits,
        "全部 24 组候选解",
        True,
    )
    doc.p(
        "以下频率使用各簇内部的合适分母。会议档次用该簇 screen 篇数，CCF 分区用该簇 CCF 篇数，稿型用整簇篇数；人类均分只取有评审的 screen 论文。联合簇与各语料的簇均独立拟合，同号不表示同一组。"
    )
    for pop in POP:
        c = d["clusters"][pop]
        m = c["best"]
        doc.sub(f"{pop} · {m['method']}，k={m['k']}，轮廓 {f(m['sil'], 3)}")
        prof, screen, ccf, types = [], [], [], []
        for j, v in enumerate(m["centers"]):
            pp = [p for p, label in zip(c["ps"], m["lab"]) if label == j]
            sc = subset(pp, "screen")
            cc = subset(pp, "ccf_dev")
            prof.append(
                (
                    j + 1,
                    cluster_name(v),
                    len(pp),
                    *[f(z) for z in v],
                    f(sum(v)),
                    pct(np.mean([p.hard == 0 for p in pp])),
                )
            )
            if sc:
                freq = Counter(p.tier for p in sc)
                screen.append(
                    (
                        j + 1,
                        len(sc),
                        prop(len(sc) - freq["Reject"], len(sc)),
                        *[prop(freq[t], len(sc)) for t in TIERS[:4]],
                        f(np.mean([p.human for p in sc])),
                    )
                )
            if cc:
                freq = Counter(p.tier for p in cc)
                ccf.append((j + 1, len(cc), *[prop(freq[t], len(cc)) for t in reversed(TIERS[4:])]))
            freq = Counter(p.type for p in pp)
            types.append((j + 1, len(pp), *[prop(freq[t], len(pp)) for t in TYPES]))
        doc.table(("簇", "画像", "篇数", *SHORT, "总分均值", "个体无硬伤占比"), prof)
        fold = pop != "联合"
        if screen:
            doc.table(
                ("簇", "会议篇", "录用", "拒稿", "海报", "亮点", "口头", "人类均分"),
                screen,
                pop + " · 会议录拒与人类评分",
                fold,
            )
        if ccf:
            doc.table(("簇", "CCF 篇", "A", "B", "C", "目录外"), ccf, pop + " · CCF 分区", fold)
        doc.table(("簇", "篇数", "方法", "理论", "实证", "资源"), types, pop + " · 稿型组成", fold)
    doc.table(
        ("五折按篇预测", "总分", "仅用簇", "总分＋簇"),
        [(k, *[f(x, 3) for x in v]) for k, v in d["cv"].items()],
        "相同论文上的折外 AUC",
    )
    doc.p(
        "折叠按届次×录拒或 CCF 档次分层。每个训练折重新标准化、选择算法与 k、拟合中心及结果模型，验证篇只分配至最近中心。录拒用带届次项的 L2 逻辑回归，CCF 用岭回归预测四档顺序；惩罚强度固定为 1，截距免罚。AUC 只比较同届录拒或不同 CCF 档次的可比对，同分计半。一次分层五折是内部对照，没有外部验证。"
    )
    doc.p(
        "在相同的折外比较中，两类目标都是总分得分最高。联合的大簇内部仍有硬伤稿。自然簇可告诉作者先补机制还是先补证据，但不足以给单篇指定发表层级。"
    )
    doc.fig("3B")
    it = d["items"]
    zero = [ITEMS[i] for i, v in enumerate(it["avg"].T) if np.max(v) == 0]
    one = [ITEMS[i] for i, v in enumerate(it["avg"].T) if np.min(v) == 1]
    doc.p(
        "每行保留该篇两轮可用判项的均值；纵向用平均连接聚类，横向沿用 Phi 聚类。"
        + "全为 1 的项为 "
        + ("、".join(one) or "无")
        + "，全为 0 的项为 "
        + ("、".join(zero) or "无")
        + "。"
        "标签与 V1 分数在行旁展示。S_B1 的录用组通过率比拒稿组高约 24 个百分点，A_S1、L_S2 均高约 18 个百分点；"
        "这些列仍同时出现录用与拒稿。将明示边界或普遍痛点写出来的条目几乎人人过，难以排序。"
    )


def noise(doc, ps, d, aux):
    doc.section("m4", "四　重测波动与证据来源")
    doc.fig("4A")
    rows = []

    def gstat(lab, pp):
        group = [p for p in pp if len(p.good) >= 2]
        pair = [p.pair() for p in pp if p.pair()]
        if not group:
            return
        vals = [abs(a["total"] - b["total"]) for a, b in pair]
        rows.append(
            (
                lab,
                len(group),
                f(np.mean([p.spread for p in group])),
                f(np.mean([p.sd for p in group])),
                prop(sum(p.spread >= 1.5 for p in group), len(group)),
                len(pair),
                f(np.mean(vals)) if vals else "—",
            )
        )

    for pop in POP:
        gstat(pop, subset(ps, pop))
    for attr, vals in (("type", TYPES), ("carrier", CARRIERS)):
        for v in vals:
            gstat(NAME[v], [p for p in ps if getattr(p, attr) == v])
    for label in ("<6.5", "6.5–<7", "7–<8.5", "≥8.5"):
        gstat("均分 " + label, [p for p in ps if p.good and band(p.score) == label])
    doc.table(
        ("分层", "可重测篇", "均值极差", "平均样本 SD", "极差 ≥1.5", "固定轮对篇", "r1/r2 平均绝对差"),
        rows,
    )
    q = [p for p in ps if p.pair()]
    for field, other, label in (("type", "carrier", "稿型"), ("carrier", "type", "载体")):
        _, r, perm = adjusted_factor(
            q, field, lambda p: abs(p.pair()[0]["total"] - p.pair()[1]["total"]), other
        )
        doc.p(
            f"将机会统一为 r1/r2，并控制语料×届次×档次及另一分层变量，{label}解释两轮绝对差剩余方差 {pct(r)}，层内置换 p={f(perm, 3)}。"
        )
    doc.p(
        "原生 PDF 的两轮平均绝对差约 0.74 分，初稿 MD/TeX 约 0.41 分；原生 PDF 只有 23 篇。三轮比两轮有更多机会出现大极差，载体也随届次和来源变化，不能据此判定 PDF 造成波动。"
    )
    cmp = aux["repeat"]
    doc.table(
        ("同一篇论文", "轮次", "十次实测中的五个总分", "均分", "样本 SD"),
        [
            (
                k,
                "5",
                "、".join(f"{v:g}" for v in cmp[t]["totals"]),
                f(cmp[t]["mean"]),
                f(cmp[t]["sample_sd"]),
            )
            for k, t in (("PDF", "before"), ("TeX", "after"))
        ],
        "同稿不同载体的小对照（1 篇，10 个有效回执）",
    )
    doc.p(
        f"这篇论文两个入口均分相差 {abs(cmp['after']['mean'] - cmp['before']['mean']):.2f} 分。单篇的独立重测只能描述该稿，对所有原生 PDF 的系统性效应仍缺少跨稿同文对照。"
    )
    doc.fig("4B-r12")
    doc.fig("4B-all")
    rows = []
    adj = []
    for mode, t in zip(("r1→r2", "全部有效轮对"), d["trans"]):
        for lab, m, cross in zip(SHORT, t["counts"], t["cross"]):
            j = int(np.argmax(cross))
            off = m.sum() - np.trace(m)
            vals = np.array([m[i, i + 1] + m[i + 1, i] for i in range(8)])
            k = int(np.argmax(vals))
            adj.append(
                (
                    mode,
                    lab,
                    int(off),
                    prop(int(off), t["pairs"]),
                    f"{k / 2:g}↔{(k + 1) / 2:g}",
                    int(vals[k]),
                    f"{j / 2:g}↔{(j + 1) / 2:g}",
                    int(cross[j]),
                )
            )
            rows.append((mode, lab, *[int(v) for v in cross]))
    doc.table(("轮对", "维度", "异档对", "异档率", "最多直接半分跳", "次数", "最常跨的界", "次数"), adj)
    doc.table(
        ("轮对", "维度", *[f"{j / 2:g}↔{(j + 1) / 2:g}" for j in range(8)]),
        rows,
        "八条边界逐条清点",
        True,
    )
    doc.p(
        "异档对数衡量是否变档。直接半分跳只计恰好相邻两档；跨界次数将长跳经过的每条边界各计一次。矩阵则保留起点终点的条件概率。全轮对按时间从早到晚；三轮齐备篇贡献 3 对，同篇轮对相关。决定是否重写锚点时应同时看绝对次数和起始行分母。"
    )
    doc.fig("4C")
    frozen, cov, claims = d["evidence"]
    full = [(p, a, b, t) for p, a, b, t in frozen if np.isfinite(a + b)]
    arr = np.array([t for p, a, b, t in full])
    msw = np.mean(np.diff(arr, axis=2) ** 2) / 2
    mse = np.mean(np.diff(arr.mean(2), axis=1) ** 2)
    between = max(0, (mse - msw) / 2)
    doc.p(
        f"40 篇冻结判读中，有 {len(full)} 篇两套证据各两判齐备。同一批齐备篇，同包重判绝对差均值 {f(np.mean([a for _, a, b, t in full]))}，两包均分绝对差 {f(np.mean([b for _, a, b, t in full]))}。"
        f"以套内差平方均值的一半估计判档方差 {f(msw, 3)}，从两包均分差平方均值扣除套内方差后除以 2，得到包间方差 {f(between, 3)}，占合计 {pct(between / (between + msw))}。"
        "包间差也包括主张和证据角色变化。方差分量依赖嵌套、误差独立等假设。"
    )
    rows = []
    for p, a, b, t in sorted(
        frozen, key=lambda r: (not np.isfinite(r[2]), -r[2] if np.isfinite(r[2]) else 0, r[0].id)
    ):
        rows.append((p.id, NAME[p.type], *[f(v, 1) for v in t.ravel()], f(a), f(b)))
    doc.table(
        (
            "盲号",
            "稿型",
            "包1 判1",
            "包1 判2",
            "包2 判1",
            "包2 判2",
            "同包绝对差均值",
            "两包均分绝对差",
        ),
        rows,
        "全部 40 篇冻结判读",
        True,
    )
    doc.p(
        f"有两份有效自由证据的 {len(claims)} 对中，主张逐字相同 {sum(c[0] for c in claims)} 对，语义复核判同 {sum(c[1] for c in claims)} 对，整包完全相同 {sum(c[2] for c in claims)} 对。表述改变不能直接解释为研究主张改变。"
    )
    rows = []
    for i, lab in enumerate(("引言英数词数", "编号块数", "四维选句 Jaccard", "V2 范围限定数")):
        for name, source in (
            ("所有可配对论文", cov),
            ("冻结 40 篇的可配对子集", [v for v in cov if v[0].judges]),
        ):
            vals = [(c[i], y) for _, y, c in source if np.isfinite(c[i] + y)]
            xx, yy = zip(*vals) if vals else ([], [])
            rows.append((name, lab, len(vals), f(corr(xx, yy), 3), f(corr(xx, yy, True), 3)))
    doc.table(("样本", "协变量", "配对篇", "Pearson", "Spearman"), rows)
    doc.p(
        "长度按输入块的英数词计数，切块数取编号块总数。Jaccard 先比较 r1/r2 各维选句编号集合，再平均四维。范围限定数量只在 V2 有效轮读取，先作篇内平均；预测对象是同篇 V1 两轮绝对差。全可用样本的四个秩相关绝对值均约为 0.10 或更小，不能由这些协变量给单稿跳分作因果归因。"
    )


def missingness(doc, ps, d, aux):
    doc.section("m5", "五　哪些论文更容易缺测")
    doc.fig("5")
    sc = subset(ps, "screen")
    cc = subset(ps, "ccf_dev")
    vv = [p for p in ps if p.v2]

    def rec(p):
        return any(r["status"] == "recognized" for r in p.runs.values())

    rows = []
    for name, grp in (("会议 200 篇", sc), ("CCF 120 篇", cc)):
        for status in ("recognized", "citation_or_schema_fail", "unusable", "redaction"):

            def hit(r):
                return r.get("redaction", False) if status == "redaction" else r["status"] == status

            rows.append(
                (
                    name,
                    NAME.get(status, "脱敏引文（引文失败子集）"),
                    sum(any(hit(r) for r in p.runs.values()) for p in grp),
                    sum(hit(r) for p in grp for r in p.runs.values()),
                    sum(not p.good and any(hit(r) for r in p.runs.values()) for p in grp),
                )
            )
    doc.table(("样本", "原因", "至少一轮发生篇", "槽位数", "全轮缺测且出现此原因篇"), rows)
    doc.p(
        "认出弃权涉及 screen 的 23/200 篇。Oral 为 6/22（27.3%），Spotlight 为 7/26（26.9%），Poster 为 9/112（8.0%），Reject 为 1/40（2.5%）。这意味着可评分论文的档次构成发生了变化。"
    )
    rows = []
    for e in ED:
        cells = []
        for tier in TIERS[:4]:
            grp = [p for p in sc if p.tier == tier and p.edition == e]
            cells.append(prop(sum(rec(p) for p in grp), len(grp)))
        rows.append((e, *cells))
    doc.table(("认出率 · 届次×档次", "拒稿", "海报", "亮点", "口头"), rows)
    prof = []
    for status in (True, False):
        grp = [p for p in sc if rec(p) == status]
        zhuman = {
            p.id: v
            for e in ED
            for gg in [[p for p in sc if p.edition == e]]
            for p, v in zip(
                gg,
                (np.array([q.human for q in gg]) - np.mean([q.human for q in gg]))
                / np.std([q.human for q in gg]),
            )
        }
        known = [p for p in grp if p.good]
        prof.append(
            (
                "曾认出" if status else "从未认出",
                len(grp),
                len(known),
                f(np.mean([p.human for p in grp])),
                f(np.mean([zhuman[p.id] for p in grp])),
                f(np.mean([p.score for p in known])),
            )
        )
    doc.table(
        ("论文组", "登记篇", "仍可算 V1 篇", "早期人类均分", "人类届内 z 均值", "已观测 V1 均分"), prof
    )
    rows = []
    for name, n, (v, ok, total, lo, hi), ci in d["op"]:
        rows.append(
            (
                name,
                n,
                f"{ok}/{total}",
                f(v, 3),
                interval(ci, lambda x: f(x, 3)),
                interval((lo, hi), lambda x: f(x, 3)),
            )
        )
    doc.table(
        ("同届 Oral–Poster", "有分论文", "可比对／登记对", "AUC", "篇级自举 95%", "含缺分的保守界"),
        rows,
    )
    doc.p(
        "AUC 等于同届一篇 Oral 的分数高于一篇 Poster 的比例，同分计半。95% 区间在届次×档次内重抽论文 1,200 次。保守界把所有缺一侧的可比对分别计全输与全赢，处理的是缺测不确定性。登记 689 对中，可用均值只有 496 对，AUC 0.483，保守界 0.348–0.628。可用均值一行以实际有效轮定义篇分，三轮齐备一行则将未齐备稿的三轮均分视作未知。人类分高和高档稿更常被认出，但无从观察这些稿在弃权轮本会得几分；无法断定 Oral–Poster AUC 被系统压低。"
    )
    red = [p for p in cc if any(r.get("redaction") for r in p.runs.values())]
    doc.table(
        ("CCF 脱敏引文失败论文", "分区", "稿型", "本篇标有替换符", "失败槽及原始定位"),
        [
            (
                p.id,
                NAME[p.tier],
                NAME[p.type],
                "是" if p.redacted else "否",
                " / ".join(s + " " + r["detail"] for s, r in p.runs.items() if r.get("redaction")),
            )
            for p in red
        ],
    )
    flagged = [p for p in cc if p.redacted]
    doc.p(
        f"CCF 有 {len(flagged)} 篇输入含脱敏块，实际因脱敏引文失败 {len(red)} 篇。不能把所有含替换符的论文都算作失败。"
    )
    delta = aux["summary"]["missing_and_cost"]["delta_missing"]
    doc.p(
        f"Stage 2A 保留 60 篇×2 轮的 120 个机会。V1 缺 2 槽，V2 缺 11 槽，净增加 {100 * delta['estimate']:.1f} 个百分点；冻结论文配对自举 95% 区间为 {interval(delta['ci95'], pct)}。11 槽中 7 次认出整稿、4 次引文不合格。下表保留同篇同轮的 V1 状态，两版失败可以重叠。"
    )
    rows = []
    for p in vv:
        for slot, r in p.v2.items():
            old = p.runs[slot]
            if r["status"] == old["status"] == "valid":
                continue
            where = "—"
            if r["status"] == "recognized":
                where = "整篇认出弃权，无单项故障"
            if r["status"] == "citation_or_schema_fail":
                block = r["detail"].split("/")[0]
                ans = r["answer"]
                hits = [k for k, v in ans["items"].items() if block in v["excerpt_ids"]]
                hits.extend(
                    "范围限定 " + str(j)
                    for j, v in enumerate(ans["scope_qualifiers"], 1)
                    if block in v["excerpt_ids"]
                )
                where = r["detail"] + " · 引用该块：" + "、".join(hits)
            rows.append(
                (p.id, p.edition, NAME[p.tier], slot, NAME[old["status"]], NAME[r["status"]], where)
            )
    doc.table(("盲号", "届次／年", "档次", "轮", "V1", "V2", "回执中的失败位置"), rows)
    doc.p(
        case_notes()["failed_citations_note"]
    )


def decisions(doc, ps, d, aux):
    doc.section("m7", "七　下一轮标尺应验证什么")
    doc.sub("已有数据直接支持的判断")
    doc.p(
        "档数。联合与 screen 的四维几何各偏好五簇，CCF 偏好四簇，联合轮廓系数仅 0.365。簇内录拒与分区交错，按录用比例寻找的最佳门槛还会换届移动。现有证据不支持宣称存在五档或三档可保证命中的投稿线。若要给作者行动建议，比较有依据的是区分多处短板、单处需补证和四维均达线，再把短板维度写在档名旁。"
    )
    rows = []
    for lab, pred in (
        ("多处短板（≥2 个）", lambda n: n >= 2),
        ("单处需补证（1 个）", lambda n: n == 1),
        ("四维均达线（0 个）", lambda n: n == 0),
    ):
        grp = [p for p in ps if p.good and pred(p.hard)]
        blocks = []
        for ed in ICLR:
            pp = [p for p in grp if p.edition == ed]
            blocks.append(prop(sum(p.tier != "Reject" for p in pp), len(pp)))
        cc = subset(grp, "ccf_dev")
        sc = subset(grp, "screen")
        rows.append(
            (
                lab,
                len(grp),
                *blocks,
                prop(sum(p.tier in ("A", "B") for p in cc), len(cc)),
                f(np.mean([p.human for p in sc])) if sc else "—",
            )
        )
    doc.table(
        ("候选行动档", "有效篇", "ICLR-2023 录用", "ICLR-2025 录用", "CCF A+B", "会议人类均分"), rows
    )
    doc.p(
        "分界线。全部 646 个轮对里，① 的 2↔2.5 边界被跨过 78 次，1.5↔2 被跨过 66 次；③ 的 1.5↔2 被跨过 56 次。① 前两条既影响排序，1.5↔2 还直接改变“有无硬伤”。固定 r1/r2 时① 的热点次序对调，说明宜一起修订这两条锚点。"
    )
    doc.p(
        case_notes()["scope_note"]
    )
    diag = aux["summary"]["item_diagnostics"]["S_B2"]
    ext = aux["summary"]["external"]["screen"]
    doc.p(
        f"清单结构。S_B2 通过率 {pct(diag['pass']['estimate'])}（95% 区间 {interval(diag['pass']['ci95'], pct)}），低通过率让它几乎成了一票否决。缺少逐篇人工核定的范围越界标签，因而无法估计错杀率。"
        f"进阶子分的同届 AUC 为 {f(ext['strength_score']['mean']['auc']['estimate'], 3)}，95% 区间 {interval(ext['strength_score']['mean']['auc']['ci95'])}；基础子分为 {f(ext['floor_score']['mean']['auc']['estimate'], 3)}，同篇 V1 为 {f(ext['V1']['mean']['auc']['estimate'], 3)}。某些进阶项有信号，三项恒过，另有进阶项组间差接近零，整套进阶项的准确性仍待验证。"
    )
    floor = [k for k in ITEMS if "_B" in k]
    gates = []
    for t in ("会议录用", "会议拒稿", "CCF A/B", "CCF C/外"):
        group = [
            p
            for p in ps
            if p.vgood
            and (
                (p.corpus == "screen" and t == ("会议录用" if p.tier != "Reject" else "会议拒稿"))
                or (p.corpus == "ccf_dev" and t == ("CCF A/B" if p.tier in ("A", "B") else "CCF C/外"))
            )
        ]
        flags = [p.vgood[0]["items"] for p in group]
        gates.append(
            (
                t,
                len(flags),
                prop(sum(r["S_B2"] for r in flags), len(flags)),
                prop(sum(all(r[k] for k in floor) for r in flags), len(flags)),
                prop(sum(all(r[k] for k in floor if k != "S_B2") for r in flags), len(flags)),
            )
        )
    doc.table(
        ("已观察外部结果", "有效篇", "S_B2 单项通过", "8 个基础项全过", "其余 7 个基础项全过"),
        gates,
        "诊断 S_B2 对候选底线的实际影响",
    )
    doc.p(
        "此表用每篇首个有效 V2 轮，和 93.9% 的篇内多轮平均口径不同。去掉 S_B2 只重算门槛，能显示它挡住多少篇已经通过其他基础项的稿件。录用是外部参照，不能替代这个条款本身的人工真值。"
    )
    doc.sub("三个最小改动假设 · 待独立验证")
    doc.table(
        ("改动假设", "改动范围", "再验证时预先比较"),
        [
            (
                "1．把最常翻转的半分边界写成可核查的一对例子",
                "只改①的 1.5/2/2.5 及③的 1.5/2。相近前作、可比条件、核心证据各给一个正反对照。",
                "相同匿名证据双判。先比较相邻转移和四维底线翻转，再核查同届录拒 AUC 与 CCF 有序 AUC 有无损失。",
            ),
            (
                "2．把核心结论越界和次要外推分开记录",
                "保留 S_B2 编号。核心结论与结果矛盾才触发底线；次要外推或材料不足记为待补证。同时保留进阶分作描述。",
                "盲评先人工标清真正的主张越界。在同篇比较错杀、漏判、有效回执率及证据条款定位失败。",
            ),
            (
                "3．用三档补稿建议加短板名称",
                "沿用原四维分与 <2 计数，附上短板原句。不同重测轮若跨档则显示“需复核”，先验证行动档能否重现。",
                "先冻结三档，再看换轮一致率、各档人类均分与同届录用比例梯度，并与单一总分比较；档位不授予确定录用概率。",
            ),
        ],
    )
    doc.p("这些改动尚未实施。探索中用过的 320 篇与其中的 60 篇都不能再充当独立确认数据。")


def method_end(doc, ps):
    doc.section("index", "附录　逐篇索引与复现")
    doc.p(
        "下方可筛选 320 篇登记论文，空白值显示为“—”。筛选联动逐篇索引以及图 1A、1B、1D、3A、4A 的论文散点。箱体、曲线、簇中心和分母沿用图注所列全样本。图表可放大，按 Escape 可退出。"
    )
    doc.paper_index(ps)
    doc.p(
        "在仓库根目录执行 .venv/bin/python -B -m evaluation.eda_report。只读复用 local/reliability-audit-v1/deps 的 NumPy，固定种子 20261210。代码、测试与复现说明位于 evaluation/eda_report/。输出为 figures/ 下 15 个 SVG、report.md、report.html 和验收摘要 checks.json。"
    )
    doc.p(
        "输入限定为 Stage 1 的名单、两步回执及语义复核，Stage 2A 的名单、配对 V1、V2 回执与冻结汇总，两个阶段对应已登记槽位的原答，历史压缩参考分和同稿 PDF/TeX 回执。共享早评按每行首尾的盲号先过滤，再解析 JSON。人类评分仅从获准的 local/sol-v2-study-release/screen-human.jsonl.gz 按同一白名单补查；用论文盲号、届次、评审 ID、修改时间、来源和正文 SHA-256 逐条核对。分析程序拒绝联网，实验数据只能按明确路径只读打开。"
    )
