from decimal import Decimal

from .protocol import DIMS

NAMES = ("①前作推进", "②机制", "③证据", "④下游影响")
WHY = {
    "error_precision_or_rare_jump": "单篇半宽或大跳分",
    "advice_flip": "补稿建议翻转",
    "external_auc": "同届录拒 AUC",
    "availability": "两组可用率",
}


def num(x, percent=False):
    return "无估计" if x is None else (f"{x:.1%}" if percent else f"{x:.3f}")


def show(x, p=False):
    est = num(x["estimate"], p)
    ci = ", ".join(num(v, p) for v in x["ci95"])
    bound = ", ".join(num(v, p) for v in x["missing_bounds"])
    return f"{est} [{ci}] ⟨{bound}⟩"


def render(s):
    lines = ["# 冻结 V1 永久留出验收", ""]

    def prose(t):
        lines.extend([t, ""])

    def heading(t):
        lines.extend(["## " + t, ""])

    def table(h, rows):
        lines.extend(["| " + " | ".join(h) + " |", "|" + "---|" * len(h)])
        lines.extend("| " + " | ".join(map(str, r)) + " |" for r in rows)
        lines.append("")

    def ratio(m):
        return f"{m['events']}/{m['n']} · " + show(m, True)

    decision = s["decision"]
    ex = s["execution"]
    k = s["curves"]["4"]
    au = s["external"]["accept"]
    money = s["cost"]
    reference = s["types"]
    failed = [WHY[key] for key, passed in decision["criteria"].items() if not passed]
    prose(
        "**"
        + decision["recommendation"]
        + "**。"
        + (
            "四项事前验收线全部通过。"
            if not failed
            else "未通过的事前验收线为" + "、".join(failed) + "。"
        )
    )
    prose(
        f"永久留出名单 {s['registered']} 篇。OpenAI 收回 {s['response_identifiers']['present']}/{ex['requests']} 个带编号回执，共有 {s['response_identifiers']['papers_with_eight_distinct']} 篇拥有八个不同编号。实测费用 US${Decimal(money['known_usd']):.5f}，未知账单 {money['unknown_slots']} 笔。峰值预留加已花金额 US${Decimal(ex['budget']['peak_usd']):.5f}，上限 US${ex['budget']['cap_usd']}。"
    )
    prose(
        f"产品 K=4 每组至少三次有效。两组可直接配对 {k['paired']}/{k['registered']} 篇。单篇总分误差半宽 {num(k['halfwidth']['estimate'])} 分。≥1 分跳分 {k['jump_1']['events']}/{k['jump_1']['n']}，单侧精确 95% 上限 {num(k['jump_1']['exact_upper95'], True)}。三档建议翻转 {ratio(k['band_flip'])}。"
    )
    prose(
        f"同届录拒 AUC 为 {show(au['levels']['k4_mean'])}，与八个单轮平均的配对差为 {show(au['delta']['k4_mean-k1'])}。A、B 两组可用率分别为 {num(k['a_available']['estimate'], True)}、{num(k['b_available']['estimate'], True)}。"
    )
    if failed:
        advice = []
        if "单篇半宽或大跳分" in failed:
            advice.append("总分须附实测误差，不据半分差作确定判断")
        if "补稿建议翻转" in failed:
            advice.append("展示跨界提示和代表轮证据，由作者复核硬伤数")
        if "同届录拒 AUC" in failed:
            advice.append("只用于诊断写作，不把总分用于录用判断")
        if "两组可用率" in failed:
            advice.append("展示有效轮数，少于三轮返回缺测")
        prose("使用条件为" + "；".join(advice) + "。")
    prose(
        "方括号为固定届次×原始档次、按论文成组的 10,000 次配对 bootstrap 95% 区间。尖括号为全部登记论文的缺测保守界。误差曲线独立比较 A 组前 k 轮和 B 组前 k 轮，从实测回执直接计算。"
    )
    table(
        ["门槛", "事前标准", "通过"],
        [
            [WHY[n], r, "是" if decision["criteria"][n] else "否"]
            for n, r in (
                (
                    "error_precision_or_rare_jump",
                    "1.96×SEM <0.5 且 SEM <0.255，或 ≥1 分跳分的单侧精确上限 ≤3%",
                ),
                ("advice_flip", "三档翻转率双侧 95% 区间上限 <6%"),
                ("external_auc", "K4 AUC 下限 >0.5 且 K4−K1 配对点差 ≥0"),
                ("availability", "A、B ≥3/4 有效率分别 ≥95%"),
            )
        ],
    )
    heading("两组独立重测的误差曲线")
    labels = {"1": "1/1", "2": "2/2", "3": "3/3", "4": "≥3/4", "4_complete": "4/4 齐备"}
    table(
        ["有效轮数", "配对篇/200", "SEM", "95% 单篇误差半宽", "MPAD", "ICC(1,1)"],
        [
            [l, r["paired"], *[show(r[n]) for n in ("sem", "halfwidth", "mpad", "icc")]]
            for name, l in labels.items()
            for r in [s["curves"][name]]
        ],
    )
    table(
        [
            "口径",
            "跳分",
            "事件/配对、比例及区间",
            "单侧精确 95% 上限",
            "缺测全跳时单侧上限",
        ],
        [
            [
                l,
                th,
                ratio(m),
                num(m["exact_upper95"], True),
                num(m["all_missing_jump_upper95"], True),
            ]
            for name, l in labels.items()
            for th, n in (("≥0.5", "jump_0.5"), ("≥1.0", "jump_1"))
            for m in [s["curves"][name][n]]
        ],
    )
    table(
        ["口径", "三档翻转", *NAMES],
        [
            [l, ratio(r["band_flip"]), *[ratio(r["dimension_flip"][n]) for n in DIMS]]
            for name, l in labels.items()
            for r in [s["curves"][name]]
        ],
    )
    heading("代表轮与边界提示")
    prose(
        "代表轮取四维距该组均值 L1 最近的有效轮，同距取最早轮。展示一致指代表轮与组均值给出相同补稿档。任一维有效轮极差 ≥1 或同时出现低于 2 和达到 2 的轮次即提示。另列总分极差。"
    )
    table(
        [
            "口径/组",
            "有效篇",
            "三档相同",
            "四项阈值侧全同",
            "代表轮总分绝对差",
            "四维 L1",
            "任一维提示",
            "总分极差 ≥1",
        ],
        [
            [
                labels[k] + g,
                r["available"],
                ratio(r["same_advice"]),
                ratio(r["same_all_dimension_sides"]),
                show(r["absolute_total_difference"]),
                show(r["mean_vector_l1"]),
                ratio(r["warning_any"]),
                ratio(r["total_range_ge1"]),
            ]
            for k, rr in s["medoid"].items()
            for g in "ab"
            for r in [rr[g]]
        ],
    )
    table(
        ["口径/组", "指标", *NAMES],
        [
            [labels[k] + g, lab, *[ratio(v[n]) for n in DIMS]]
            for k, rr in s["medoid"].items()
            for g in "ab"
            for key, lab in (
                ("warning_per_dimension", "触发提示"),
                ("same_side_by_dimension", "代表轮与均值同侧"),
            )
            for v in [rr[g][key]]
        ],
    )
    for key, v in s["medoid"].items():
        prose(
            f"{labels[key]} 的 A/B 代表轮展示档互相比对，翻转 {ratio(v['displayed_band_flip'])}。"
        )
    heading("同届外部区分度与人类早评")
    prose(
        f"早评直接关联初稿评语和同版本数值核验记录。{s['human']['with_score']}/{s['human']['registered']} 篇取得人类均分。记录状态 {s['human']['status']}。先按届内标准化再合并相关，Spearman 在每次重采样内重算届内并列秩。"
    )
    for m, lab in (
        ("accept", "Accept–Reject AUC"),
        ("oral", "Oral–Poster AUC"),
        ("pearson", "早期评分 Pearson"),
        ("spearman", "早期评分 Spearman"),
    ):
        d = s["external"][m]
        prose("**" + lab + "**")
        is_auc = m in ("accept", "oral")
        table(
            [
                "口径",
                "点估计、95% 区间及缺测界",
                "平均可用篇对/登记对" if is_auc else "平均有效篇数",
                "含认出缺测的保守界" if is_auc else "论文分母",
            ],
            [
                [
                    n,
                    show(v),
                    f"{v['valid_pairs_mean']:.1f}/{v['registered_pairs_mean']:.0f}"
                    if is_auc
                    else f"{v['valid_papers_mean']:.1f}",
                    " / ".join(num(x) for x in v["recognized_bounds"])
                    if is_auc
                    else str(s["registered"]),
                ]
                for n, v in d["levels"].items()
            ],
        )
        table(
            ["配对差", "点估计、95% 区间及缺测界"],
            [[n, show(v)] for n, v in d["delta"].items()],
        )
    prose(
        "K1 平均是八个单轮独立估计等权平均。K3、K4 平均是 A/B 两个组估计等权平均。同届且标签不同方可成对，同分计半。每个差值在对应预测都可用的相同论文上计算。认出专属界把涉及认出未出分的篇对补成全错或全对，其他缺测另见全分母界。"
    )
    heading("各届三档补稿建议的外部梯度")
    table(
        [
            "届次",
            "组",
            "硬伤数",
            "入档篇 / 届次登记",
            "录用比例",
            "早评有效篇",
            "早期均分",
        ],
        [
            [
                ed,
                arm,
                band if band != "2" else "≥2",
                f"{r['papers_classified_in_band']}/{r['registered_edition']}",
                show(r["accept"], True),
                r["early_human"]["n"],
                show(r["early_human"]),
            ]
            for ed, arms in s["gradients"].items()
            for arm, groups in arms.items()
            for band, r in groups.items()
        ],
    )
    prose("同届只有录用稿时不能估计录拒 AUC。各届各档比例反映这批论文的抽样组成。")
    heading("稿型分布与开发集现象复验")
    table(
        ["组", "稿型", "有效/登记", "维度", "Q10", "Q25", "Q50", "Q75", "Q90"],
        [
            [
                arm,
                t,
                f"{r['valid']}/{r['registered']}",
                n,
                *[show(q) for q in qs.values()],
            ]
            for arm, types in reference["quantiles"].items()
            for t, r in types.items()
            for n, qs in r["scores"].items()
        ],
    )
    table(
        ["控制变量", "A 稿型增量方差", "置换 p", "B 稿型增量方差", "置换 p", "B−A"],
        [
            [
                m,
                show(r["a"], True),
                num(r["a"]["permutation_p"]),
                show(r["b"], True),
                num(r["b"]["permutation_p"]),
                show(r["delta"], True),
            ]
            for m, r in reference["type_partial_r2"]["models"].items()
        ],
    )
    r = reference["type_partial_r2"]["models"]["also_carrier"]
    prose(
        f"开发集的 12.3% 用作参照。相同控制项下，留出 A 组为 {num(r['a']['estimate'], True)}，B 组为 {num(r['b']['estimate'], True)}，各自层内置换 p 为 {num(r['a']['permutation_p'])} 和 {num(r['b']['permutation_p'])}。参照值是否落入两组重采样区间分别为 "
        + "、".join(
            "是"
            if None not in r[g]["ci95"] and r[g]["ci95"][0] <= 0.123 <= r[g]["ci95"][1]
            else "否"
            for g in "ab"
        )
        + "。"
    )
    table(
        [
            "组",
            "簇3/有效",
            "理论+实证占簇比例",
            "占完整样本对应比例",
            "占比差",
            *NAMES,
            "逐篇仅②低于2",
            "描述性复现",
        ],
        [
            [
                arm,
                f"{r['members']}/{r['classified']}",
                show(r["theory_empirical_in_cluster"], True),
                show(r["theory_empirical_overall"], True),
                show(r["mix_difference"], True),
                *[show(r["mean_dims"][d]) for d in DIMS],
                show(r["literal_mechanism_only_within_cluster"], True),
                "是" if r["profile_reappears_descriptively"] else "否",
            ]
            for arm, r in reference["cluster3"].items()
        ],
    )
    prose(
        "簇3按开发集预先冻结的五个中心及标准差分配。描述性复现须同时出现②均值最低、理论与实证稿在簇中占比高于本组完整样本。逐篇仅②低于2单列核对。"
    )
    heading("缺测审计与可用率")
    audit = s["missing"]
    table(
        ["原因", "槽/1600", "槽位比例", "至少涉及一轮的论文/200", "论文比例"],
        [
            [
                n,
                r["slots"],
                show(r["slot_rate"], True),
                r["papers"],
                show(r["paper_rate"], True),
            ]
            for n, r in audit["all"].items()
        ],
    )
    table(
        [
            "届次与档次",
            "槽位/论文",
            "认出 槽/篇",
            "不可用 槽/篇",
            "引文或格式 槽/篇",
            "其中脱敏 槽/篇",
            "API 槽/篇",
        ],
        [
            [
                cell,
                f"{r['slots']}/{r['papers']}",
                *[
                    f"{r['reasons'][n]['slots']}/{r['reasons'][n]['papers']}"
                    for n in (
                        "recognized",
                        "unusable",
                        "citation_or_schema_fail",
                        "REDACTION",
                        "api_error",
                    )
                ],
            ]
            for cell, r in audit["by_edition_tier"].items()
        ],
    )
    v = audit["availability"]
    prose(
        f"单轮可用率 {show(v['single'], True)}。≥3/4 的 A、B 组相对单轮分别改变 {show(v['a']['delta_vs_single'], True)}、{show(v['b']['delta_vs_single'], True)}。同篇重复回执涉及的所有槽均计 API 缺测。"
    )
    heading("结算与复核")
    table(
        ["波次", "批次数", "请求数", "本波预留", "提交时已花加预留", "按回执结算"],
        [
            [
                w.upper(),
                4,
                800,
                r["reserve_usd"],
                r["at_reservation_usd"],
                r["known_usd"],
            ]
            for w, r in ex["budget"]["waves"].items()
        ],
    )
    table(
        ["K", "组", "单篇 Batch 美元", "同用量 Sync 折算美元"],
        [
            [k, name, show(r["batch"]), show(r["sync_equivalent"])]
            for k, arms in money["by_k"].items()
            for name, r in arms.items()
        ],
    )
    prose(
        f"原文指纹匹配 {s['registered']} 篇，脱敏扫描命中 {ex['scan']['hit_papers']} 篇、{ex['scan']['hit_blocks']} 块。逐篇有效轮、代表轮、边界提示及回执编号见 [逐篇核查](paper-audit.json)。详细区间和保守界见 [统计汇总](summary.json)。[事前登记](request_plan.json) 与 [两波账本](budget.json) 可独立核对。"
    )
    return "\n".join(lines)
