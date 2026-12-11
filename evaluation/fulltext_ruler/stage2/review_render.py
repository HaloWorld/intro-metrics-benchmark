"""Chinese review tables for the fixed Stage 2B analysis, including an early stop."""

from .common import read
from .review_files import output, save, save_bytes
from .review_protocol import ARMS
from .review_metrics import METHODS, VALUES
from ..stage1.protocol import DIMS

NAMES = {
    "main": "主队列 · ICLR 2023 单一 TeX 载体",
    "pdf": "原生 PDF 伴随队列",
    "iclr2025_pdf": "ICLR 2025 原生 PDF 子集",
}
DISPLAY = {
    "equal": "七维等权",
    "dual_track_60_40": "双轨 60/40",
    "direct": "直接综合分",
    "oof_ridge": "OOF Ridge",
    "oof_ridge_plus_risks": "OOF Ridge + 四轴",
}


def num(x, places=3):
    return "—" if x is None else f"{x:.{places}f}"


def pct(x):
    return "—" if x is None else f"{100 * x:.1f}%"


def ci(x):
    if not x or x["value"] is None:
        return "—"
    v = num(x["value"])
    return v + " [" + ", ".join(num(i) for i in x["ci95"]) + "]" if x["ci95"] else v


def table(lines, heads, rows):
    lines += ["", "| " + " | ".join(heads) + " |", "|" + "|".join("---" for _ in heads) + "|"]
    for r in rows:
        lines.append(
            "| " + " | ".join(str(x).replace("|", "&#124;").replace("\n", " ") for x in r) + " |"
        )
    lines.append("")


def render(ev, b, dry):
    tests = read(output("tests.json"))
    pre = read(output("preflight.json"))
    gate = ev["canary"]
    completed = sum(a["transport"].get("completed", 0) for a in b["by_arm"].values())
    trunc = sum(a["incomplete"] for a in b["by_arm"].values())
    recognized = sum(a["recognized"] for a in b["by_arm"].values())
    scored = sum(a["semantic"].get("scored", 0) for a in b["by_arm"].values())
    insufficient = sum(a["semantic"].get("insufficient", 0) for a in b["by_arm"].values())
    summary = {
        "stage": "2B",
        "status": ev["status"],
        "submitted": b["submitted"],
        "completed_responses": completed,
        "completion_rate": completed / b["submitted"] if b["submitted"] else None,
        "truncated": trunc,
        "recognized": recognized,
        "valid_scores": scored,
        "insufficient": insufficient,
        "actual_usd": b["actual_usd"],
        "unsettled_reserve_usd": b["unsettled_reserve_usd"],
        "ceiling_usd": b["ceiling_usd"],
        "limit_usd": "32.0",
        "manifest_sha256": dry["manifest_sha256"],
        "cohort_sha256": dry["cohort_sha256"],
        "cards_sha256": dry["cards_sha256"],
        "claims": 157,
        "canary": gate,
        "by_arm": b["by_arm"],
        "citation_audit_all_rounds": ev["citation_audit_all_rounds"],
        "tests": tests,
        "d2_card_strata_r1": ev["d2_card_strata_r1"],
    }
    lines = [
        "# Stage 2B · 证据先行评分与直接前作对照",
        "",
        f"共提交 {b['submitted']}/314 条，服务端完成 {completed} 条。有效评分 {scored} 条，认出稿件弃权 {recognized} 条，证据不足弃权 {insufficient} 条，截断 {trunc} 条。按每条官方回执核算费用为 ${b['actual_usd']}，未结预留 ${b['unsettled_reserve_usd']}，付费上限 $32。",
        "",
        f"314 条真实报文均取得免费服务端计数，共有 {pre['input_tokens']:,} 个输入 token。按所有输出上限 {pre['full_output_tokens']:,} 个 token，加每百万输入 $1.25、每百万输出 $5，满额上界为 ${pre['total_ceiling']}。",
        "",
        f"冻结的 100 篇主队列、17 篇原生 PDF 和 40 篇稳定性子集均来自 Stage 1A。两臂按轮次绑定 117 份 r1 与 40 份 r2 的 Stage 1B 原始主张回执，新增前置费用为 $0。314 条报文涉及 {dry['image_instances']:,} 次原图输入，各图逐项核对原始散列。10 篇的冻结前作卡为空，D2 在这些稿件上依据正文独立评分。",
        "",
        "## 账单与金丝雀",
    ]
    table(
        lines,
        [
            "臂",
            "已提交",
            "服务端完成",
            "有效评分",
            "截断",
            "认出",
            "其他状态",
            "平均输入 token",
            "平均输出 token",
            "每次均费 USD",
            "含重跑每篇均费 USD",
            "小计 USD",
        ],
        [
            (
                arm,
                x["submitted"],
                x["transport"].get("completed", 0),
                x["semantic"].get("scored", 0),
                x["incomplete"],
                x["recognized"],
                ", ".join(
                    f"{k} {v}"
                    for k, v in x["semantic"].items()
                    if k not in {"scored", "recognized", "incomplete"}
                )
                or "—",
                num(x["mean_input"], 1),
                num(x["mean_output"], 1),
                num(x["mean_cost_usd"], 5),
                num(x["mean_cost_per_unique_paper_including_reruns"], 5),
                x["usd"],
            )
            for arm, x in b["by_arm"].items()
        ],
    )
    lines.append(
        "金丝雀在看回执前固定为五篇主队列，两臂分别判定。每臂计分稿中至少一轴 major 的比例须低于 80%，块内短引精确命中须达到 95%，同时核对零截断、生成顺序、合法外部 ID 和零卡 D2 评分。"
    )
    table(
        lines,
        ["臂", "有效评分", "至少一轴 major", "块内精确", "结构、顺序及外部 ID", "放行"],
        [
            (
                a,
                x["scored"],
                f"{x['any_major']}/{x['scored']} · {pct(x['major_rate'])}",
                f"{x['exact']}/{x['quotes']} · {pct(x['quote_rate'])}",
                "通过" if x["clean_format_order_transport_and_ids"] else "未通过",
                "通过" if x["pass"] else "停止",
            )
            for a, x in gate["by_arm"].items()
        ],
    )
    if output("canary-extension.json").exists():
        extension = read(output("canary-extension.json"))
        first = read(output("audit/canary-first.json"))
        summary["canary_extension"] = {
            "first": first,
            "extra": extension["groups"]["canary-extra"],
            "combined_n": 12,
        }
        lines += [
            "",
            "首批 10 条中的唯一零卡稿在两臂均返回 recognized。经单独批准，从原 314 条中按原种子顺序取下一篇零卡主队列稿的两个原始请求，以上表格按累计 12 条逐臂复核。首批回执与原阈值完整保留。[初批检查](audit/canary-first.json) · [补充批登记](canary-extension.json)",
        ]
    if ev["status"] == "stopped_at_canary":
        lines += [
            f"**金丝雀未过放行线，剩余 {314 - b['submitted']} 条未提交。** 金丝雀抽样只用于诊断，无法据此估算 100 篇主队列或 17 篇 PDF 队列的性能、迁移和重跑稳定性。"
        ]
        zero = [
            v for v in read(output("audit/canary-reads.json")) if v["arm"] == "D2" and v["cards"] == 0
        ]
        zero_scored = sum(v["state"] == "scored" for v in zero)
        lines += [
            "",
            "零卡 D2 实际回执为 "
            + "、".join(v["id"][:8] + " · " + v["state"] for v in zero)
            + f"。其中 {zero_scored} 篇依据正文取得评分。",
        ]
        table(
            lines,
            ["盲号", "臂", "卡数", "状态", "major 风险轴", "块内精确", "生成顺序"],
            [
                (
                    x["id"][:8],
                    x["arm"],
                    x["cards"] if x["cards"] is not None else "—",
                    x["state"],
                    ", ".join(x["major_axes"] or []) or "—",
                    f"{x['exact']}/{x['quotes']}",
                    "通过" if x["raw_order_valid"] else "异常",
                )
                for x in read(output("audit/canary-reads.json"))
            ],
        )
        lines += [
            "### 可离线完成的历史对照",
            "",
            "以下仅使用 Stage 1B 已有回执。双轨 60/40 与本轮公式一致，五种口径的完整结果均保存在 evaluation.json。",
        ]
        table(
            lines,
            ["历史队列", "臂", "计分", "N", "ρ_mean", "ρ_one", "AUC", "高档 AUC"],
            [
                (
                    NAMES[g],
                    a,
                    DISPLAY[m],
                    v["n"],
                    ci(v["rho_mean"]),
                    ci(v["rho_one"]),
                    ci(v["auc"]),
                    ci(v["high_auc"]),
                )
                for g, arms in ev["historical_controls_only"].items()
                for a, measures in arms.items()
                for m, v in measures.items()
            ],
        )
        table(
            lines,
            [
                "指定案例",
                "档次",
                "历史 B 等权/名次",
                "历史 D 等权/名次",
                "金丝雀 B2 等权",
                "金丝雀 D2 等权",
            ],
            [
                (
                    x["blind_id"][:8],
                    x["tier"],
                    *[
                        num(x["historical"][a]["equal"]) + "/" + num(x["historical"][a]["rank"], 1)
                        for a in ("B", "D")
                    ],
                    *[
                        num(x["canary"][a]["equal"])
                        if x["canary"][a]["state"] == "scored"
                        else x["canary"][a]["state"]
                        for a in ARMS
                    ],
                )
                for x in ev["case_status_before_release"]
            ],
        )
    else:
        no_cards = ev["d2_card_strata_r1"]["zero"]
        lines += [
            "",
            f"D2 的 {no_cards['planned']} 篇零卡 r1 稿件共 {no_cards['states'].get('scored', 0)} 篇取得合规评分，返回的外部对比条数为 {no_cards['external_comparisons']}。全部状态见 summary.json。",
        ]
        headline = {}
        for group, g in ev["cohorts"].items():
            headline[group] = {
                "human": g["human"],
                "equal": {a: g["scores"][a]["equal"] for a in ("B", "D", *ARMS)},
                "equal_paired": {k: v["equal"] for k, v in g["paired"].items()},
                "any_major": {a: g["calibration"][a]["any_major"] for a in ("B", "D", *ARMS)},
            }
        summary["primary"] = headline
        summary["transfer"] = {
            a: {x: r["metrics"] for x, r in z.items()} for a, z in ev["transfer"].items()
        }
        summary["stability"] = {
            a: {
                k: v
                for k, v in ev["cohorts"]["main"]["stability"][a]["equal"].items()
                if k != "per_paper"
            }
            for a in ARMS
        }
        summary["cases"] = [r["blind_id"] for r in ev["cases"]]
        primary = headline["main"]
        q = primary["equal"]
        delta = primary["equal_paired"]["D2−B2"]
        lines += [
            "",
            "## 主结果",
            "",
            f"主队列的七维等权分，B2 与人类均分的相关为 {num(q['B2']['rho_mean']['value'])}，D2 为 {num(q['D2']['rho_mean']['value'])}。在同一批有效论文上，加入直接前作卡后的 Δρ 为 {ci(delta['rho_mean'])}，ΔAUC 为 {ci(delta['auc'])}。",
            f"主队列计分稿中，至少出现一个 major 的占比由历史 B 的 {pct(primary['any_major']['B']['fraction'])} 变为 B2 的 {pct(primary['any_major']['B2']['fraction'])} 和 D2 的 {pct(primary['any_major']['D2']['fraction'])}。是否提升了区分力，以同篇配对差及其区间判断。",
            "原生 PDF 伴随队列的 7 篇录用稿全部为 Poster，两个 PDF 表的高档对 Poster AUC 均无可比较的稿件。",
            "D2 对 B2 的配对差衡量增加冻结前作及其对比步骤的效果。相对历史 B、D 的变化还含评分锚点和证据生成顺序等协议更新。",
        ]
        new_b = primary["equal_paired"]["B2−B"]
        lines.append(
            f"在 B2 与历史 B 均有效的 {new_b['n']} 篇上，Δρ_mean 为 {ci(new_b['rho_mean'])}，ΔAUC 为 {ci(new_b['auc'])}。"
        )
        if all(
            z["ci95"] and z["ci95"][0] <= 0 <= z["ci95"][1] for z in (delta["rho_mean"], delta["auc"])
        ):
            lines.append(
                "加入前作对比后的两项配对区间都跨过零，本批数据尚不能确认前作卡提高了排序能力。"
            )
        risk_read = ev["cohorts"]["main"]["paired"]["D2−B2"]["oof_ridge_plus_risks"]
        lines += [
            "",
            f"将七维分与四轴风险一起校准时，主队列 D2 相对 B2 的 Δρ_mean 为 {ci(risk_read['rho_mean'])}，ΔAUC 为 {ci(risk_read['auc'])}。这一比较属于次要分析，区间未做多重比较校正。",
        ]
        accepted_counts = [
            ev["cohorts"]["pdf"]["calibration"][a]["tier_means"]["Poster"]["n"]
            - ev["cohorts"]["iclr2025_pdf"]["calibration"][a]["tier_means"]["Poster"]["n"]
            for a in ARMS
        ]
        if accepted_counts == [0, 0]:
            lines += [
                "",
                "原生 PDF 伴随队列中，两篇 2023 年录用稿在两臂均弃权。该届只有两篇拒稿获得评分，既缺可比较的录拒对，也低于计算届内相关所需的三篇。两臂的伴随队列相关和录拒 AUC 因此全部来自 2025 年的 5 篇录用与 8 篇拒稿。",
            ]
        rep_b, rep_d = (summary["stability"][arm] for arm in ARMS)
        lines += [
            "",
            f"七维等权分的独立两轮重跑中，B2 有 {rep_b['paired']}/40 篇、D2 有 {rep_d['paired']}/40 篇双轮均可评分，平均绝对分差分别为 {num(rep_b['mean_absolute_difference'])} 与 {num(rep_d['mean_absolute_difference'])}。两轮取均值后，录拒 AUC 的配对变化分别为 {ci(rep_b['gain']['auc'])} 与 {ci(rep_d['gain']['auc'])}。",
        ]
        lines += [
            "",
            "下表的范围涵盖弃权影响。涉及缺分稿件的同届录拒对分别按全错或全对计入，得到全队列的保守上下界。",
        ]
        table(
            lines,
            ["队列", "臂", "七维等权有效篇数", "已评分录拒对/全部同届录拒对", "全分母录拒 AUC 范围"],
            [
                (
                    NAMES[g],
                    a,
                    f"{scores['n']}/{ev['cohorts'][g]['n']}",
                    f"{scores['full_denominator_auc']['observed_pairs']}/{scores['full_denominator_auc']['all_pairs']}",
                    " 至 ".join(num(v) for v in (scores["full_denominator_auc"]["bounds"] or []))
                    or "—",
                )
                for g, values in headline.items()
                for a, scores in values["equal"].items()
            ],
        )
        lines += [
            "",
            "以下方括号为 95% 区间。每篇论文权重相同，每次在届次与档次内按论文重抽，共 1,999 次。录拒 AUC 与高档对 Poster AUC 只比较同届，高档指 Oral 或 Spotlight。ρ_one 衡量随机单个人评。缺测和弃权计入总分母，有效分数进入成绩表。",
        ]
        for name, g in ev["cohorts"].items():
            lines += ["", f"## {NAMES[name]}（N = {g['n']}）"]
            human = g["human"]
            lines += [
                "",
                f"同批人类分半 ρ 为 {num(human['split_half_rho']['value'])}，两两 ρ 为 {num(human['pair_rho']['value'])}。人类均分录拒 AUC 为 {num(human['mean_auc']['value'])}，单人录拒 AUC 为 {num(human['single_reviewer_auc']['value'])}。",
            ]
            rows = []
            for a in ("B", "D", *ARMS):
                for m in METHODS:
                    r = g["scores"][a][m]
                    rows.append(
                        (
                            a,
                            DISPLAY[m],
                            r["n"],
                            ci(r["rho_mean"]),
                            ci(r["rho_one"]),
                            ci(r["auc"]),
                            ci(r["high_auc"]),
                        )
                    )
            table(
                lines,
                ["臂", "计分", "有效篇数", "ρ_mean", "ρ_one", "录拒 AUC", "高档 vs Poster AUC"],
                rows,
            )
            lines += ["### 同篇配对差"]
            table(
                lines,
                [
                    "比较",
                    "计分",
                    "配对篇数",
                    "Δρ_mean [95%]",
                    "Δρ_one [95%]",
                    "ΔAUC [95%]",
                    "Δ高档 AUC [95%]",
                ],
                [
                    (
                        pair,
                        DISPLAY[m],
                        x["n"],
                        ci(x["rho_mean"]),
                        ci(x["rho_one"]),
                        ci(x["auc"]),
                        ci(x["high_auc"]),
                    )
                    for pair, v in g["paired"].items()
                    for m, x in v.items()
                ],
            )
        lines += [
            "## 主队列训练后直接预测 ICLR 2025 原生 PDF",
            "",
            "特征标准化、缺失风险填补和 Ridge 系数只用主队列中有评分的论文拟合。目标届评分只用于报告结果。两组预设 alpha 均列出。",
        ]
        table(
            lines,
            ["臂", "特征", "alpha", "训练篇数", "目标有效篇数", "ρ_mean", "ρ_one", "AUC"],
            [
                (
                    a,
                    "七维 + 四轴" if label.startswith("plus") else "七维",
                    x["alpha"],
                    x["training_n"],
                    x["test_n"],
                    ci(x["metrics"]["rho_mean"]),
                    ci(x["metrics"]["rho_one"]),
                    ci(x["metrics"]["auc"]),
                )
                for a, v in ev["transfer"].items()
                for label, x in v.items()
                if x["metrics"]
            ],
        )
        for name, g in ev["cohorts"].items():
            lines += [
                "",
                f"## 校准体检 · {NAMES[name]}",
                "",
                "维度描述与单维相关使用 r1。风险等级编码为 none 0、minor 1、major 2，单轴相关剔除 uncertain。",
            ]
            table(
                lines,
                [
                    "同篇比较",
                    "共同有效篇数",
                    "原创性",
                    "重要性",
                    "社区价值",
                    "前作定位",
                    "至少一轴 major",
                ],
                [
                    (
                        f"B → {a}",
                        x["n"],
                        *[
                            f"{num(x['historical_B']['dimensions'][d], 2)} → {num(x['current']['dimensions'][d], 2)}"
                            for d in VALUES
                        ],
                        f"{pct(x['historical_B']['any_major'])} → {pct(x['current']['any_major'])}",
                    )
                    for a, x in g["paired_calibration_to_B"].items()
                    if x["n"]
                ],
            )
            table(
                lines,
                ["臂", "维度", "均值", "SD", "IQR", "众数占比", "对人类均分 ρ"],
                [
                    (
                        a,
                        d,
                        num(x["distribution"].get("mean")),
                        num(x["distribution"].get("sd")),
                        num(x["distribution"].get("iqr")),
                        pct(x["distribution"].get("modal_share")),
                        ci(x["rho_mean"]),
                    )
                    for a in ("B", "D", *ARMS)
                    for d, x in g["calibration"][a]["dimensions"].items()
                ],
            )
            table(
                lines,
                ["臂", "风险轴", "none", "minor", "major", "uncertain", "风险对人类均分 ρ（N）"],
                [
                    (
                        a,
                        d,
                        *[
                            f"{x['counts'][lv]} · {pct(x['rates'][lv])}"
                            for lv in ("none", "minor", "major", "uncertain")
                        ],
                        ci(x["rho_mean"]) + f" ({x['rho_mean']['n']})",
                    )
                    for a in ("B", "D", *ARMS)
                    for d, x in g["calibration"][a]["risks"].items()
                ],
            )
            table(
                lines,
                ["臂", "有效数", "至少一轴 major 的论文"],
                [
                    (a, z["scored"], pct(z["any_major"]["fraction"]))
                    for a, z in g["calibration"].items()
                ],
            )
            table(
                lines,
                ["臂", "指标", "Oral", "Spotlight", "Poster", "Reject", "有观测档次单调"],
                [
                    (
                        a,
                        d,
                        *[
                            num(z["tier_means"][t][d], 2)
                            for t in ("Oral", "Spotlight", "Poster", "Reject")
                        ],
                        {True: "是", False: "否", None: "—"}[z["monotone_over_observed_tiers"][d]],
                    )
                    for a, z in g["calibration"].items()
                    for d in (*DIMS, "equal", "dual_track_60_40", "direct")
                ],
            )
        lines += [
            "## 40 篇主队列重跑",
            "",
            "每种读法均使用独立 r2 与对应轮次的主张选位。SEM 为两轮分差平方均值除以二后开方。K=2 与 K=1 的比较只取同篇两轮均有效的稿件。",
        ]
        table(
            lines,
            [
                "臂",
                "计分",
                "配对篇数",
                "MPAD",
                "跳 ≥1（Wilson 95%）",
                "跳 ≥0.5",
                "SEM",
                "95% 半宽",
                "r1–r2 ρ",
                "K2−K1 Δρ_mean",
                "K2−K1 ΔAUC",
            ],
            [
                (
                    a,
                    DISPLAY[m],
                    x["paired"],
                    num(x["mean_absolute_difference"]),
                    pct(x["jump_ge_1"]["fraction"])
                    + " ["
                    + ", ".join(map(pct, x["jump_ge_1"]["wilson95"] or []))
                    + "]",
                    pct(x["jump_ge_0_5"]["fraction"]),
                    num(x["SEM"]),
                    num(x["halfwidth95"]),
                    ci(x["rho"]) if x["rho"] else "—",
                    ci(x["gain"]["rho_mean"]),
                    ci(x["gain"]["auc"]),
                )
                for a, v in ev["cohorts"]["main"]["stability"].items()
                for m, x in v.items()
            ],
        )
        lines += [
            "## 程序级引文核验",
            "",
            "块内精确要求 B 编号存在且短引在指定块内逐字唯一。严格全篇另要求所有短引均来自主体或附录，外部 ID 也都属于当稿。主成绩保留结构合法、判断说明完整且外部 ID 合法的评分。",
        ]
        for a, audit in ev["citation_audit_all_rounds"].items():
            exact = audit["block_exact"]
            external = audit["prior_ids_legal"]
            msg = f"{a} 两轮合计 {exact['count']}/{exact['denominator']} 条短引在指定正文块内精确命中（{pct(exact['fraction'])}）。"
            if external["denominator"]:
                msg += f"外部前作 ID 有 {external['count']}/{external['denominator']} 个属于本篇冻结卡列表。"
            lines += ["", msg]
        table(
            lines,
            ["队列", "臂", "轮次", "评分尝试", "短引数", "块内精确", "严格全篇", "合法前作 ID"],
            [
                (
                    name,
                    a,
                    rep,
                    x["score_attempts"],
                    x["quotes"],
                    pct(x["block_exact"]["fraction"]),
                    pct(x["strict_papers"]["fraction"]),
                    f"{x['prior_ids_legal']['count']}/{x['prior_ids_legal']['denominator']}"
                    if x["prior_ids_legal"]["denominator"]
                    else "—",
                )
                for name, g in ev["cohorts"].items()
                for a, v in g["citation_audit"].items()
                for rep, x in v.items()
                if x["score_attempts"]
            ],
        )
        table(
            lines,
            ["严格子集", "臂", "计分", "N", "ρ_mean", "ρ_one", "录拒 AUC", "高档 AUC"],
            [
                (
                    name,
                    a,
                    DISPLAY[m],
                    x["n"],
                    ci(x["rho_mean"]),
                    ci(x["rho_one"]),
                    ci(x["auc"]),
                    ci(x["high_auc"]),
                )
                for name, g in ev["cohorts"].items()
                for a, v in g["strict"].items()
                for m, x in v.items()
            ],
        )
        lines += [
            "## 六篇指定案例",
            "",
            "等权分的名次按对应主队列或 ICLR 2025 的有效稿计算，并列取平均名次。共同分母名次限于四臂都有分的稿件。前作对照引文均按冻结卡核对。",
        ]
        by_case = ev["cases"]
        oral = by_case[1]["reads"]["D2"]
        first_reject = by_case[4]["paired_changes"]["D2−B2"]
        second_reject = by_case[5]["paired_changes"]["D2−B2"]
        if (
            oral["rank"] is not None
            and first_reject["rank_gain"] is not None
            and second_reject["rank_gain"] is not None
        ):
            lines += [
                "",
                f"会议列为 Oral 的 {by_case[1]['blind_id'][:8]} 在 D2 中排第 {num(oral['rank'], 1)}/{oral['n']}。在 2025 年两篇指定拒稿上，加入前作卡后，{by_case[4]['blind_id'][:8]} 的名次变化为 {first_reject['rank_gain']:+.1f} 位，{by_case[5]['blind_id'][:8]} 为 {second_reject['rank_gain']:+.1f} 位（正值为上升）。",
            ]
        for c in ev["cases"]:
            lines += [
                "",
                f"### {c['blind_id'][:8]} · {NAMES[c['cohort']]} · {c['tier']}",
                "",
                f"人类均分 {num(c['human_mean'], 2)}，冻结前作卡 {c['cards']} 张。",
            ]
            table(
                lines,
                [
                    "臂",
                    "七维等权",
                    "直接分",
                    "队列名次/有效篇数",
                    "共同分母名次",
                    "major 轴",
                    "新意证据块",
                ],
                [
                    (
                        a,
                        num(x["scores"]["equal"] if x["scores"] else None),
                        num(x["scores"]["direct"] if x["scores"] else None, 0),
                        f"{num(x['rank'], 1)}/{x['n']}",
                        f"{num(x['common_rank'], 1)}/{x['common_n']}",
                        ", ".join(x["major_axes"] or []) or "—",
                        x["originality_anchor"] or "—",
                    )
                    for a, x in c["reads"].items()
                ],
            )
            table(
                lines,
                ["同篇比较", "共同分母", "等权分变化", "名次上升数（负值为下降）"],
                [
                    (label, x["n"], num(x["equal_delta"]), num(x["rank_gain"], 1))
                    for label, x in c["paired_changes"].items()
                ],
            )
            for item in c["reads"]["D2"]["comparisons"]:
                lines += ["", f"{item['id']} · {item['anchor']}　{item['comparison']}"]
        lines += [
            "",
            "七维等权是预设主指标。双轨分按价值四维均值的 60% 加支撑三维均值的 40% 计算。OOF Ridge 与扩展四轴版本均固定五折、alpha=1，训练折内标准化及填补。2025 子集沿用 17 篇 PDF 队列的折外预测。配对区间固定已得到的折外预测。两个历史臂都按相同五种读法复算。",
        ]
    lines += [
        "",
        "## 复算与证据",
        "",
        f"Stage 2 全量单测通过 {tests['count']} 项。队列 SHA-256 为 `{dry['cohort_sha256']}`，前作卡为 `{dry['cards_sha256']}`。",
        "使用已保存回执离线重做评测可运行 `.venv/bin/python -B -m evaluation.fulltext_ruler.stage2.review evaluate`，独立核对指标与账单可将最后一项换为 `verify`。",
        "",
        "[逐笔账单](billing-reconciliation.json) · [评测明细](evaluation.json) · [全部服务端计数](preflight.json) · [主张回执绑定](claims-bindings.json) · [金丝雀逐篇检查](audit/canary-reads.json) · [单测日志](tests.log)",
    ]
    save_bytes("report.md", ("\n".join(lines) + "\n").encode())
    save("summary.json", summary)
