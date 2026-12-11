from decimal import Decimal

from .checklist import DEFINITIONS, DIMENSIONS

COLUMNS = {
    "total": "总分",
    "advance": "① 相对前作推进",
    "mechanism": "② 机制为何有效",
    "support": "③ 主张与证据匹配",
    "leverage": "④ 问题分量与外延价值",
    "floor_score": "底线项合计",
    "strength_score": "进阶项合计",
}
GATES = {
    "a_leverage": "④最大单档占比 <65%",
    "b_stability": "单篇稳定性",
    "c_accept_reject": "同届录拒总分 AUC",
    "d_missing": "缺测率未显著上升",
}
FLOORS = {
    "all_8": "8 项全过",
    "at_least_7_and_support": "至少 7 项且两条支撑项均过",
    "both": "两种均满足",
}
AUC_RULES = {
    "point": "配对差点估计 ≥0",
    "ci_zero": "95% 下限 ≥0",
    "ci_minus_003": "95% 下限 ≥−0.03",
}


def number(x, percent=False):
    if x is None:
        return "未定"
    return f"{100 * x:.1f}%" if percent else f"{x:.3f}"


def cell(m, pct=False):
    lo, hi = m["ci95"]
    a, b = m["missing_bounds"]
    bounds = f"{number(a, pct)}, {number(b, pct) if b is not None else '无有限上界或不可识别'}"
    return f"{number(m['estimate'], pct)} [{number(lo, pct)}, {number(hi, pct)}] ⟨{bounds}⟩"


def render(s):
    e, decision = s["execution"], s["decision"]
    dist, st, ext = s["distribution"], s["stability"], s["external"]
    lines = [
        "# Stage 2A 引言核查清单快筛",
        "",
        f"**阶段结论　{decision['overall']}**",
        "",
    ]

    def heading(title):
        lines.extend(["", "## " + title, ""])

    def table(headers, rows):
        lines.extend(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)])
        lines.extend("| " + " | ".join(str(x) for x in row) + " |" for row in rows)
        lines.append("")

    lines += [
        (
            f"60 篇原文指纹全部匹配，V1 复用首两轮历史回执。V2 本次提交 {e['submitted_slots']} 次，"
            f"取得 {e['distinct_response_ids']} 个不同的回执编号，重复编号 {e['reused_ids']} 个。"
            f"已核算 US${Decimal(e['known_usd']):.6f}，未知账单 {e['unknown_bills']} 条。"
            f"提交前估算 US${Decimal(e['estimated_usd']):.4f}，保守预留 US${Decimal(e['reserved_usd']):.4f}，上限 US${e['cap_usd']}。"
        ),
        "",
        (
            f"两版两轮均有效 {s['paired_four_valid']}/60 篇，其中顶会 {s['by_corpus']['screen']['paired_four_valid']}/40 篇，"
            f"CCF {s['by_corpus']['ccf_dev']['paired_four_valid']}/20 篇。以下括号依次给出论文级配对 bootstrap 95% 区间和缺测保守界。"
            f"重采样 {s['bootstrap_replicates']:,} 次。阶段结论只适用于这次快筛。"
        ),
        "",
    ]
    table(
        ["参考线", "结论", "观测值"],
        [
            [
                GATES["a_leverage"],
                decision["checks"]["a_leverage"],
                f"同篇 V1 {cell(dist['V1']['leverage']['largest_bin_share'], True)}，V2 {cell(dist['V2']['leverage']['largest_bin_share'], True)}",
            ],
            [
                GATES["b_stability"],
                decision["checks"]["b_stability"],
                f"V2−V1 的 ICC 差 {cell(st['delta']['ICC'])}，噪声比差 {cell(st['delta']['SEM/SD_between'])}。两种底线翻转差见重测表。",
            ],
            [
                GATES["c_accept_reject"],
                decision["checks"]["c_accept_reject"],
                f"两轮平均总分 AUC 配对差 {cell(ext['screen']['total']['mean']['auc_minus_v1'])}",
            ],
            [
                GATES["d_missing"],
                decision["checks"]["d_missing"],
                f"V2−V1 缺测率差 {cell(s['missing_and_cost']['delta_missing'], True)}",
            ],
        ],
    )
    choice = decision["choice"]
    if choice:
        lines += [
            f"采用的录拒判线为{AUC_RULES[choice['auc_rule']]}。稳定性替代判线采用{FLOORS[choice['floor_rule']]}。",
            "",
        ]
    else:
        lines += ["下表列出预先登记的判定口径。总体栏在各口径一致时直接给出结论。", ""]
    table(
        ["AUC 判线", "底线翻转替代条件", "稳定性", "录拒", "总体"],
        [
            [
                AUC_RULES[v["choice"]["auc_rule"]],
                FLOORS[v["choice"]["floor_rule"]],
                v["checks"]["b_stability"],
                v["checks"]["c_accept_reject"],
                v["overall"],
            ]
            for v in decision["sensitivity"]
        ],
    )

    heading("16 条核查项")
    lines += [
        "通过率按论文平均。两轮均有效的论文用于计算翻转率。录拒差为录用减拒稿，CCF 差为 A/B 减 C/目录外。每项的完整核查条件见清单定义。",
        "",
    ]
    rows = []
    for item in DEFINITIONS:
        v = s["item_diagnostics"][item["id"]]
        rows.append(
            [
                item["id"] + " " + item["name"],
                f"{v['papers_any']}/{v['papers_both']}",
                cell(v["pass"], True),
                cell(v["flip"], True),
                cell(v["screen_gap"], True),
                cell(v["screen_auc"]["mean"]["auc"]),
                cell(v["ccf_dev_gap"], True),
                "、".join(v["flags"]) or "—",
            ]
        )
    table(
        [
            "核查项",
            "有效篇数 任一轮/两轮",
            "通过率",
            "翻转率",
            "录拒通过率差",
            "录拒 AUC",
            "CCF 通过率差",
            "标记",
        ],
        rows,
    )

    heading("分数分布")
    lines += [
        "下列分布均为同一批四个评分齐备的论文。SD 为两轮实得分合并的标准差。熵按各自合法档数归一化，另列统一半分档计算的熵。",
        "",
    ]
    for name, vv in dist.items():
        lines.extend(["**" + name + "**", ""])
        table(
            [
                "指标",
                "均值",
                "SD",
                "IQR",
                "众数",
                "最大单档占比",
                "归一化熵",
                "统一半分格熵",
            ],
            [
                [
                    COLUMNS[k],
                    cell(o["mean"]),
                    cell(o["sd"]),
                    cell(o["iqr"]),
                    "、".join(f"{n:g}" for n in o["modal_levels"]) or "未定",
                    cell(o["largest_bin_share"], True),
                    cell(o["normalized_entropy"]),
                    cell(o["entropy_common_half_grid"]),
                ]
                for k, o in vv.items()
            ],
        )
    table(
        ["V2 分值", "底线项分布", "进阶项分布"],
        [
            [k, cell(v, True), cell(dist["V2"]["strength_score"]["histogram"][k], True)]
            for k, v in dist["V2"]["floor_score"]["histogram"].items()
        ],
    )

    heading("同篇重跑稳定性")
    lines += [
        "SEM 以分为单位，ICC 为单次测量重测相关性。噪声比用 SEM 除以随机效应模型估计的篇间标准差，越低越好。",
        "",
    ]
    keys = [
        ("总分 SEM", "total/SEM"),
        ("平均绝对差", "total/MPAD"),
        ("ICC(1,1)", "ICC"),
        ("篇间标准差", "SD_between"),
        ("SEM / SD_between", "SEM/SD_between"),
        *[(COLUMNS[d] + " SEM", d + "/SEM") for d in DIMENSIONS],
        ("分项 L1 均值", "L1_mean"),
        ("总分不变且分项抵消", "cancellation"),
        ("在相同总分中抵消", "cancellation_given_total_equal"),
    ]
    table(
        ["指标", "V1", "V2"],
        [
            [
                label,
                cell(st["V1"][k], k.startswith("cancellation")),
                cell(st["V2"][k], k.startswith("cancellation")),
            ]
            for label, k in keys
        ],
    )
    table(
        ["过线规则", "V1 四项全 ≥2 翻转率", "V2 翻转率", "配对差"],
        [
            [
                label,
                cell(st["V1"]["four_ge_2"], True),
                cell(st["V2"][k], True),
                cell(st["delta"][k], True),
            ]
            for k, label in FLOORS.items()
            if k != "both"
        ],
    )
    table(
        ["分项 L1 差", "V1 比例", "V2 比例"],
        [
            [k, cell(v, True), cell(st["V2"]["L1_distribution"][k], True)]
            for k, v in st["V1"]["L1_distribution"].items()
        ],
    )

    heading("跨档区分度")
    for corpus, results in ext.items():
        label = "同届录用与拒稿" if corpus == "screen" else "CCF 四档有序，仅作探索参考"
        lines += [f"**{label}**", ""]
        rows = []
        for key, data in results.items():
            if key == "V1":
                continue
            for rnd in ("r1", "r2", "mean"):
                x, y = results["V1"][rnd], data[rnd]
                pairs = data["r1"]
                rows.append(
                    [
                        COLUMNS[key],
                        {"r1": "第一轮", "r2": "第二轮", "mean": "轮均值"}[rnd],
                        f"{pairs['valid_pairs']}/{pairs['registered_pairs']}",
                        cell(x["auc"]),
                        cell(y["auc"]),
                        cell(y["auc_minus_v1"]),
                        cell(x["ties"], True),
                        cell(y["ties"], True),
                    ]
                )
        table(
            [
                "V2 指标",
                "轮次",
                "有效/登记论文对",
                "V1 总分 AUC",
                "V2 AUC",
                "配对差",
                "V1 同分",
                "V2 同分",
            ],
            rows,
        )

    heading("缺测与每篇费用")
    table(
        [
            "版本",
            "两轮均有效/登记篇数",
            "有效率",
            "识别",
            "不可用",
            "引文或格式失败",
            "其中脱敏",
            "API 缺测",
        ],
        [
            [
                name,
                f"{m['papers_both_valid']}/{m['registered_papers']}",
                cell(m["valid_rate"], True),
                *[
                    f"{m['status_slots'][k]} 次 / {m['status_papers'][k]} 篇"
                    for k in ("recognized", "unusable", "citation_or_schema_fail")
                ],
                f"{m['redaction_slots']} 次 / {m['redaction_papers']} 篇",
                f"{m['status_slots']['api_error']} 次 / {m['status_papers']['api_error']} 篇",
            ]
            for name, m in s["missing_and_cost"].items()
            if name != "delta_missing"
        ],
    )
    table(
        [
            "版本",
            "单篇单轮 Batch 美元",
            "单篇两轮 Batch 美元",
            "单篇单轮 Sync 折算美元",
            "单篇两轮 Sync 折算美元",
            "本组已知费用",
        ],
        [
            [
                name,
                *[
                    cell(m[k])
                    for k in (
                        "batch_one_run_usd",
                        "batch_two_runs_usd",
                        "sync_equivalent_one_run_usd",
                        "sync_equivalent_two_runs_usd",
                    )
                ],
                f"US${Decimal(m['known_batch_usd']):.6f}",
            ]
            for name, m in s["missing_and_cost"].items()
            if name != "delta_missing"
        ],
    )
    lines += [
        "V1 费用来自历史回执。V2 实花只含本次两个独立 Batch。缺测率按登记槽位计算，同一篇可涉及多种缺测原因。小样本的区间与缺测保守界应与点估计一起使用。",
        "",
    ]
    return "\n".join(lines)
