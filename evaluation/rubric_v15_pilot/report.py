from decimal import Decimal

from .protocol import DIMS

DIM_NAMES = ("①前作推进", "②机制", "③主张与证据", "④问题分量与推进杠杆")
RULE = {
    "sum_decreases": "四处合计严格下降",
    "none_increases": "四处均不升且至少一降",
    "each_decreases": "四处各自严格下降",
}


def num(x, pct=False):
    if x is None:
        return "未定"
    return f"{x:.1%}" if pct else f"{x:.3f}"


def cell(m, pct=False):
    a, b = m["ci95"]
    l, h = m["missing_bounds"]
    return f"{num(m['estimate'], pct)} [{num(a, pct)}, {num(b, pct)}] ⟨{num(l, pct)}, {num(h, pct) if h is not None else '无有限界或未定'}⟩"


def render(s):
    e = s["execution"]
    st = s["stability"]
    bd = s["boundaries"]
    ex = s["external"]
    cost = s["missing_and_cost"]
    dec = s["decision"]
    lines = ["# V1.5 引言评分靶向边界验证", "", "**" + dec["recommendation"] + "**", ""]

    def heading(title):
        lines.extend(["", "## " + title, ""])

    def table(head, rows):
        lines.extend(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)])
        lines.extend("| " + " | ".join(map(str, r)) + " |" for r in rows)
        lines.append("")

    def show(v, pct=False):
        return [cell(v[k], pct) for k in ("V1", "V1.5", "delta")]

    def fmt_count(r):
        return f"{int(r['V1']['estimate'])} → {int(r['V1.5']['estimate'])}，差 {cell(r['delta'])}"

    lines.extend(
        [
            (
                f"共 60 篇，实送 {e['requests']} 次，获得 {e['unique_response_ids']} 个不同回执编号，重复编号 {e['reused_ids']} 个。"
                f"费用共 US${Decimal(e['known_usd']):.6f}，金额未知 {e['unknown_bills']} 条。预估 US${Decimal(e['estimated_usd']):.4f}，"
                f"保守预留 US${Decimal(e['reserve_usd']):.4f}，上限 US${e['cap_usd']}。"
            ),
            "",
            (
                f"主表纳入两版两轮均有效的 {s['paired']}/60 篇。各指标按论文配对重采样 {s['bootstrap_replicates']:,} 次。"
                "方括号为 95% 区间，尖括号为缺测保守界，差值为 V1.5 减 V1。"
            ),
            "",
        ]
    )
    hot = bd["hotspot_combined"]
    a = ex["screen"]["auc_delta"]["mean"]
    md = cost["delta_missing"]
    lines.extend(
        [
            (
                f"四处热点合计 {fmt_count(hot)}。总分 SEM 配对差 {cell(st['delta']['total/SEM'])}，"
                f"ICC 差 {cell(st['delta']['ICC'])}。同届录拒 AUC 差 {cell(a)}，缺测率差 {cell(md, True)}。"
            ),
            "",
        ]
    )
    lines.append(
        "主热点口径为" + RULE[dec["primary_hotspot_rule"]] + "。"
        if dec["primary_hotspot_rule"]
        else "三种热点判读均按事前登记列示。"
    )
    lines.append("")
    table(
        ["热点判线", "热点", "SEM 与 ICC", "稳定性综合", "录拒 AUC", "缺测", "建议"],
        [
            [
                RULE[k],
                *[
                    "通过" if v["conditions"][t] else "未通过"
                    for t in ("hotspots", "sem_and_icc", "stability", "auc", "missing")
                ],
                v["recommendation"],
            ]
            for k, v in dec["sensitivity"].items()
        ],
    )
    if dec["recommendation"] != "Pending hotspot definition":
        version = "V1.5" if dec["recommendation"].startswith("Go") else "冻结 V1"
        lines.extend(
            [
                f"下一阶段建议使用{version}，在 200 篇独立留出稿上执行两组独立 K=4 验收。本次交付止于开发样本快筛。",
                "",
            ]
        )
    heading("同篇重测与补稿建议")
    keys = (
        ("总分 SEM", "total/SEM"),
        ("平均绝对差 MPAD", "total/MPAD"),
        ("ICC(1,1)", "ICC"),
        ("篇间标准差", "SD_between"),
        ("SEM / 篇间标准差", "SEM/SD_between"),
        ("分项 L1 均值", "L1_mean"),
        ("总分相同且分项抵消／全部", "cancellation"),
        ("总分相同条件下的抵消率", "cancellation_given_total_equal"),
        ("三档补稿建议翻转率", "advice_flip"),
    )
    table(
        ["指标", "V1", "V1.5", "配对差"],
        [
            [
                n,
                *[
                    cell(
                        st[v][k],
                        k
                        in (
                            "cancellation",
                            "cancellation_given_total_equal",
                            "advice_flip",
                        ),
                    )
                    for v in ("V1", "V1.5", "delta")
                ],
            ]
            for n, k in keys
        ],
    )
    heading("八条边界跨界清点")
    lines.extend(
        [
            "长跳沿途每条半分界各计一次。每格先列两版实际次数，再列配对次数差、区间和缺测可达界。",
            "",
        ]
    )
    table(
        ["边界", *DIM_NAMES],
        [
            [k, *[fmt_count(bd["by_dimension"][d][k]) for d in DIMS]]
            for k in bd["by_dimension"]["advance"]
        ],
    )
    heading("稿型偏移")
    fields = (
        ("总分篇均", "total_mean"),
        ("总分篇间中位数", "total_median"),
        ("②篇均", "mechanism_mean"),
        ("②篇均 <2", "mechanism_paper_below_2"),
        ("②逐轮 <2", "mechanism_round_below_2"),
    )
    table(
        ["稿型", "配对／登记篇数", "指标", "V1", "V1.5", "配对差"],
        [
            [typ, f"{r['paired']}/{r['registered']}", lab, *show(r[k], "below" in k)]
            for typ, r in s["by_type"].items()
            for lab, k in fields
        ],
    )
    table(
        ["稿型模型", "V1 解释比例", "置换 p", "V1.5 解释比例", "置换 p", "配对差"],
        [
            [
                label,
                cell(r["V1"], True),
                num(r["V1"]["permutation_p"]),
                cell(r["V1.5"], True),
                num(r["V1.5"]["permutation_p"]),
                cell(r["delta"], True),
            ]
            for k, label in (
                ("corpus_edition_tier", "控制语料×届次×档次"),
                ("also_carrier", "另控制载体，EDA 同口径"),
            )
            for r in [s["type_effects"]["models"][k]]
        ],
    )
    lines.extend(
        [
            "置换检验在相同语料、届次和原档次内进行，共 499 次，采用加一校正。12.3% 来自此前较大样本，本表以同 60 篇的 V1 为基线。",
            "",
        ]
    )
    heading("外部区分度与硬伤梯度")
    table(
        [
            "语料",
            "轮次",
            "共同论文数",
            "可用／登记比较对",
            "V1 AUC",
            "V1.5 AUC",
            "配对差",
            "V1 同分",
            "V1.5 同分",
        ],
        [
            [
                lab,
                rnd,
                f"{row['paired_papers']}/{row['registered']}",
                f"{row['V1']['r1']['valid_pairs']}/{row['pairs']}",
                cell(row["V1"][rnd]["auc"]),
                cell(row["V1.5"][rnd]["auc"]),
                cell(row["auc_delta"][rnd]),
                cell(row["V1"][rnd]["ties"], True),
                cell(row["V1.5"][rnd]["ties"], True),
            ]
            for c, lab in (("screen", "顶会同届录拒"), ("ccf_dev", "CCF 四档，探索"))
            for row in [ex[c]]
            for rnd in ("r1", "r2", "mean")
        ],
    )
    table(
        [
            "硬伤数",
            "V1 录用轮/总轮",
            "V1 录用比例",
            "V1.5 录用轮/总轮",
            "V1.5 录用比例",
            "配对差",
        ],
        [
            [
                ("≥2" if k == "2" else k),
                f"{r['V1']['accepted_rounds']}/{r['V1']['rounds']}",
                cell(r["V1"]["rate"], True),
                f"{r['V1.5']['accepted_rounds']}/{r['V1.5']['rounds']}",
                cell(r["V1.5"]["rate"], True),
                cell(r["delta"], True),
            ]
            for k, r in ex["screen"]["advice_gradient"].items()
        ],
    )
    lines.extend(
        [
            "三档取各轮四维中低于 2 分的项数。论文两轮一起重采样。录拒配额决定本样本基率，档内比例仅作梯度比较。",
            "",
        ]
    )
    heading("四维分布与④的条件信号")
    table(
        [
            "维度",
            "版本",
            "SD",
            "IQR",
            "众数",
            "最大单档占比",
            "归一化熵",
            "新出现 ≥80% 集中",
        ],
        [
            [
                lab,
                v,
                cell(r[v]["sd"]),
                cell(r[v]["iqr"]),
                ",".join(f"{n:g}" for n in r[v]["modal_levels"]) or "无",
                cell(r[v]["largest_bin_share"], True),
                cell(r[v]["normalized_entropy"]),
                {True: "是", False: "否", None: "未定"}[r["new_near_constant"]],
            ]
            for dim, lab in zip(DIMS, DIM_NAMES)
            for r in [s["distribution"][dim]]
            for v in ("V1", "V1.5")
        ],
    )
    table(
        [
            "外部结果",
            "有效/登记",
            "维度",
            "V1 偏相关",
            "V1.5 偏相关",
            "配对差",
            "V1 增量 R²",
            "V1.5 增量 R²",
        ],
        [
            [
                lab,
                f"{q['papers']}/{q['registered']}",
                title,
                *show(m["partial_r"]),
                cell(m["incremental_r2"]["V1"], True),
                cell(m["incremental_r2"]["V1.5"], True),
            ]
            for outcome, lab in (
                ("accept", "同届录用"),
                ("early_human", "早期人类均分"),
            )
            for q in [s["conditional_signal"][outcome]]
            for dim, title in zip(DIMS, DIM_NAMES)
            for m in [q["dimensions"][dim]]
        ],
    )
    lines.extend(
        [
            "偏相关控制其余三维和届次。早期人类均分及四维先在届内标准化，各次重采样重新拟合。④的量表文本在两个版本中逐字相同。",
            "",
        ]
    )
    heading("缺测与单篇费用")
    table(
        [
            "版本",
            "有效槽/120",
            "两轮有效篇/60",
            "有效率",
            "认出",
            "不可用",
            "引文或格式",
            "其中脱敏",
            "API",
        ],
        [
            [
                v,
                f"{r['status_slots']['valid']}/120",
                f"{r['papers_both_valid']}/60",
                cell(r["valid_rate"], True),
                *[
                    f"{r['status_slots'][k]} 次/{r['status_papers'][k]} 篇"
                    for k in ("recognized", "unusable", "citation_or_schema_fail")
                ],
                f"{r['redaction_slots']} 次/{r['redaction_papers']} 篇",
                f"{r['status_slots']['api_error']} 次/{r['status_papers']['api_error']} 篇",
            ]
            for v in ("V1", "V1.5")
            for r in [cost[v]]
        ],
    )
    table(
        [
            "版本",
            "单篇单轮 Batch 美元",
            "单篇两轮 Batch",
            "单篇单轮 Sync 折算",
            "单篇两轮 Sync 折算",
            "已知费用",
        ],
        [
            [
                v,
                *[
                    cell(r[k])
                    for k in (
                        "batch_one_run_usd",
                        "batch_two_runs_usd",
                        "sync_equivalent_one_run_usd",
                        "sync_equivalent_two_runs_usd",
                    )
                ],
                f"US${Decimal(r['known_batch_usd']):.6f}",
            ]
            for v in ("V1", "V1.5")
            for r in [cost[v]]
        ],
    )
    lines.extend(
        [
            "V1 属于历史开支。本批费用仅含 V1.5 两个 Batch。单篇费用含有计费信息的缺测槽，Sync 仅按同一用量折算。",
            "",
        ]
    )
    return "\n".join(lines)
