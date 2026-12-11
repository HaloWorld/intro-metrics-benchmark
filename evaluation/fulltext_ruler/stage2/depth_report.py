"""Reviewer-facing report and compact decision data for Stage 2C."""

from decimal import Decimal

from .common import read
from .depth_files import path, put, save
from .review_render import table, ci, num, pct
from ..stage1.protocol import DIMS

LABELS = {
    "main": "ICLR 2023 主队列",
    "pdf": "原生 PDF 伴随队列",
    "iclr2025_pdf": "ICLR 2025 原生 PDF 子集",
}
TIER = ("Oral", "Spotlight", "Poster", "Reject")
KEYS = ("rho_mean", "rho_one", "auc", "high_auc")


def fraction(k, n):
    return f"{k}/{n}（{pct(k / n)}）" if n else "—"


def report_decision(delta):
    r, a = (delta[k]["ci95"] for k in ("rho_mean", "auc"))
    if r and a and r[0] > 0 and a[0] > 0:
        return "在主队列七维等权判据上，high 同时提高了人评相关与录拒区分力。"
    if r and a and r[1] < 0 and a[1] < 0:
        return "在主队列七维等权判据上，high 的人评相关与录拒区分力均下降，保留 medium。"
    if r and a and r[0] <= 0 <= r[1] and a[0] <= 0 <= a[1]:
        return (
            "主队列两项主判据的配对区间均包含零。现有结果不足以支持将默认推理深度从 medium 升为 high。"
        )
    return "主队列的人评相关与录拒 AUC 没有同时显示可靠提升。保留 medium 作为默认设置。"


def render(e, b, dry, pre):
    h = b["by_arm"]["high"]
    medium = b["by_arm"]["medium"]
    statuses = h["status"]
    part = e["status"] != "complete"
    s = {
        "stage": "2C",
        "status": e["status"],
        "submitted": h["submitted"],
        "planned": 157,
        "completed": h["transport"].get("completed", 0),
        "truncated": h["transport"].get("incomplete", 0),
        "scored": statuses.get("scored", 0),
        "recognized": statuses.get("recognized", 0),
        "insufficient": statuses.get("insufficient", 0),
        "actual_usd": b["stage2c_actual_usd"],
        "limit_usd": "18.0",
        "ceiling_usd": pre["ceiling_usd"],
        "pending_usage_reserve_usd": b["unknown_usage_reserve_usd"],
        "elapsed_seconds": b["stage2c_batch_span_seconds"],
        "roster_sha256": dry["roster_sha256"],
        "manifest_sha256": dry["manifest_sha256"],
        "claims_sha256": dry["claims_sha256"],
        "canary": e["canary"],
        "tests": read(path("tests.json")),
        "cost_and_output": b["by_arm"],
        "primary": {},
    }
    lines = [
        "# Stage 2C · 提高推理深度对全文评审的影响",
        "",
        f"Stage 2C 提交 {s['submitted']}/157 条，服务端完成 {s['completed']} 条，有效评分 {s['scored']} 条，认出弃权 {s['recognized']} 条，证据不足弃权 {s['insufficient']} 条，截断 {s['truncated']} 条。按官方用量回执核算，本轮费用为 ${s['actual_usd']}，硬上限 $18。Stage 1B 的 medium 和 157 份主张回执均直接复用。",
        "",
        f"157 条请求的免费服务端输入计数共 {pre['input_tokens']:,} token，满额输出共 {pre['capped_output_tokens']:,} token。按每百万输入 $1.25、输出 $5 得到上界 ${pre['ceiling_usd']}。",
    ]
    if part:
        s["decision"] = "金丝雀未达到预定条件，停止付费提交。"
        lines += [
            "",
            "**" + s["decision"] + "**",
            f"剩余 {157 - h['submitted']} 条未提交。五篇金丝雀单独列示，主队列、PDF 及重跑表现只列可复算的历史 medium。",
        ]
    else:
        main = e["cohorts"]["main"]
        paired = main["paired"]["equal"]
        s["decision"] = report_decision(paired)
        lines += [
            "",
            "**" + s["decision"] + "**",
            "",
            f"在主队列共同有效的 {paired['n']} 篇上，high 相对 medium 的 Δρ_mean 为 {ci(paired['rho_mean'])}，ΔAUC 为 {ci(paired['auc'])}。",
        ]
        med_rows, high_rows = (
            [v for v in b["per_request"][arm].values() if v["actual_batch_usd"] is not None]
            for arm in ("medium", "high")
        )
        bill_diff = Decimal(h["actual_batch_usd"]) - Decimal(medium["actual_batch_usd"])
        input_fields = ("input_tokens", "cached_tokens", "cache_write_tokens")
        same_input_cost = all(
            sum(v[k] for v in med_rows) == sum(v[k] for v in high_rows) for k in input_fields
        )
        extra_output = sum(v["output_tokens"] for v in high_rows) - sum(
            v["output_tokens"] for v in med_rows
        )
        s["observed_cost_change"] = {
            "batch_usd": str(bill_diff),
            "relative": float(bill_diff / Decimal(medium["actual_batch_usd"])),
            "extra_output_tokens": extra_output,
            "same_input_and_cache_totals": same_input_cost,
        }
        if same_input_cost:
            lines += [
                "",
                f"两次实验的总输入、缓存读取及写入 token 数逐项相同。high 多用 {extra_output:,} 个输出 token，157 条共多花 ${bill_diff:.5f}（{pct(s['observed_cost_change']['relative'])}）。",
            ]
        oral_med, oral_high = (main["status_by_tier"][a]["r1"]["Oral"] for a in ("medium", "high"))
        lines += [
            "",
            f"主队列的 {oral_high['planned']} 篇 Oral 中，medium 认出 {oral_med['states'].get('recognized', 0)} 篇，high 认出 {oral_high['states'].get('recognized', 0)} 篇。高档对 Poster AUC 须结合这一有效分母解读。",
        ]
        for name, c in e["cohorts"].items():
            s["primary"][name] = {
                "n": c["n"],
                "equal": {a: x["equal"] for a, x in c["scores"].items()},
                "paired": c["paired"]["equal"],
                "r1_status_by_tier": {a: status["r1"] for a, status in c["status_by_tier"].items()},
                "matched_risk_and_value": c["paired_risk_and_value"],
            }
        s["pdf_citation_audit"] = {a: z["r1"] for a, z in e["cohorts"]["pdf"]["quotes"].items()}
        s["transfer"] = {
            a: {m: z["metrics"] for m, z in runs.items()} for a, runs in e["transfer"].items()
        }
        s["cases"] = e["cases"]
        table(
            lines,
            [
                "队列",
                "推理深度",
                "等权有效篇数",
                "对人类均分 ρ",
                "对单个审稿人 ρ",
                "录拒 AUC",
                "高档 vs Poster AUC",
            ],
            [
                (LABELS[n], a, f"{x['n']}/{c['n']}", *[num(x[k]["value"]) for k in KEYS])
                for n, c in s["primary"].items()
                for a, x in c["equal"].items()
            ],
        )
        p2025 = e["cohorts"]["iclr2025_pdf"]
        lines += [
            "",
            f"2025 年只有 13 篇。同组人类两两 ρ 为 {num(p2025['human']['pair_rho']['value'])}。两个 PDF 表的录用稿均为 Poster，高档对 Poster AUC 无法估计。",
        ]
    lines += [
        "",
        "## 费用、耗时与输出长度",
        "",
        f"首个金丝雀批次创建至最后一批结束共 {num(s['elapsed_seconds'] / 60, 1)} 分钟，含金丝雀检查和分批提交时间。逐笔对账保留缓存命中、缓存写入和推理 token。Sync 为同一组实测 token 与缓存类别按仓库 Sync 费率换算，未产生 Sync 支出。",
        "请求级耗时取服务端回执的创建至完成时间。P50 和 P90 使用线性插值。",
    ]
    table(
        lines,
        [
            "深度 / 轮次",
            "请求",
            "Batch 合计 USD",
            "平均输入",
            "输出均值",
            "输出 P50",
            "输出 P90",
            "输出 Max",
            "推理 token 均值",
            "单次 Batch USD",
            "单次 Sync 折算 USD",
            "请求端耗时 P50/P90 秒",
        ],
        [
            (
                a + " / " + rep,
                z["submitted"],
                z["actual_batch_usd"],
                num(z["input_tokens"]["mean"], 0),
                *[
                    num(z["output_tokens"][k], 1 if k in ("mean", "p90") else 0)
                    for k in ("mean", "p50", "p90", "max")
                ],
                num(z["reasoning_tokens"]["mean"], 0),
                num(z["usd_per_request_batch"], 5),
                num(z["usd_per_request_sync"], 5),
                num(z["response_seconds"]["p50"], 1) + " / " + num(z["response_seconds"]["p90"], 1),
            )
            for a in ("medium", "high")
            for rep, z in [("全部", b["by_arm"][a]), *b["by_round"][a].items()]
        ],
    )
    table(
        lines,
        ["Stage 2C 批次", "条数", "大小 MB", "服务端状态", "创建至结束（分钟）"],
        [
            (
                z["group"],
                z["n"],
                num(z["bytes"] / 1e6, 2),
                z["status"],
                num((z["terminal_at"] - z["created_at"]) / 60, 2),
            )
            for z in b["stage2c_jobs"].values()
        ],
    )
    lines += [
        "",
        f"全部历史 B-medium 有 {medium['status'].get('recognized', 0)}/{medium['submitted']} 条认出弃权。含 40 篇重跑后，按每篇不同稿件分摊，medium 的 Batch 均费 ${num(medium['usd_per_paper_including_reruns_batch'], 5)}，high 为 ${num(h['usd_per_paper_including_reruns_batch'], 5)}。两次实验分别发生在各自的 Batch 时段。",
    ]
    gate = e["canary"]
    lines += [
        "",
        "## 5 条金丝雀",
        "",
        f"固定种子为 `{dry['canary_seed']}`。实际输出峰值 {gate['max_output_tokens']}，截断 {gate['truncated']} 条，短引块内精确命中 {fraction(gate['block_exact'], gate['quotes'])}。判定为{'通过' if gate['pass'] else '停止'}。放行条件为五条均完成且 JSON 合规、峰值 ≤8,500、零截断、合并短引命中率 ≥95%。",
    ]
    table(
        lines,
        ["盲号", "状态", "输出 token", "原样短引精确"],
        [
            (r["id"][:8], r["state"], r["output_tokens"], fraction(r["exact"], r["quotes"]))
            for r in gate["rows"]
        ],
    )
    lines += [
        "",
        "## 评分口径",
        "",
        "equal 为七维等权均值。equal_minus_comp 在等权分上减去 0.3 × 比较风险。value_weighted_comp 对原创性、重要性、主张支撑、实验或推导严谨性、清晰度、社区价值、前作定位依次赋权 2、1.5、0.5、1、1、1.5、1，除以 8.5，再扣同样的比较风险。以上两种扣分的 none/minor/major/uncertain 依次记 0/1/2/1。",
        "",
        "direct 是模型给出的独立综合分。两类 Ridge 分别输入七维或七维加四轴，均报告 alpha=1 和 20。五折按届次、录拒与稿型分层，同稿两轮使用同一个留出折。每个训练折只用该折训练稿的 r1 输入与人类均分，折内标准化并填补 uncertain 风险。2025 子集的 OOF 取自 17 篇 PDF 队列的留出预测。另表单独报告只用主队列拟合的零样本迁移。",
        "",
        "方括号为按届次、档次分层、以论文为单位重抽 1,999 次的 95% 区间。折外预测固定。ρ_one 使各论文等权、同篇各位审稿人等权。AUC 只比较同届，平局计半分。缺测的全分母录拒 AUC 界在 evaluation.json 中。",
    ]
    for name, c in e["cohorts"].items():
        lines += [
            "",
            f"## {LABELS[name]}（N = {c['n']}）",
            "",
            f"人类分半 ρ {num(c['human']['split_half_rho']['value'])}，两两 ρ {num(c['human']['pair_rho']['value'])}，均分 / 单人录拒 AUC {num(c['human']['mean_auc']['value'])} / {num(c['human']['single_auc']['value'])}。",
        ]
        table(
            lines,
            ["深度", "读法", "有效篇数", "ρ_mean", "ρ_one", "录拒 AUC", "高档 vs Poster AUC"],
            [
                (a, m, v["n"], *[ci(v[k]) for k in KEYS])
                for a, zz in c["scores"].items()
                for m, v in zz.items()
            ],
        )
        if c["paired"]:
            lines += ["", "### 同篇 high 减 medium"]
            table(
                lines,
                ["读法", "共同篇数", "Δρ_mean", "Δρ_one", "ΔAUC", "Δ高档 AUC"],
                [(m, z["n"], *[ci(z[k]) for k in KEYS]) for m, z in c["paired"].items()],
            )
        lines += ["", "### 各档次弃权与缺测"]
        table(
            lines,
            [
                "深度",
                "轮次",
                "档次",
                "计划/提交",
                "评分",
                "认出（占已提交）",
                "证据不足",
                "不可读",
                "截断或其他",
            ],
            [
                (
                    a,
                    r,
                    t,
                    f"{z['planned']}/{z['submitted']}",
                    v.get("scored", 0),
                    fraction(v.get("recognized", 0), z["submitted"]),
                    v.get("insufficient", 0),
                    v.get("unreadable", 0),
                    sum(
                        cn
                        for st, cn in v.items()
                        if st not in ("scored", "recognized", "insufficient", "unreadable")
                    ),
                )
                for a, rr in c["status_by_tier"].items()
                for r, tt in rr.items()
                for t, z in tt.items()
                if z["planned"]
                for v in [z["states"]]
            ],
        )
    lines += [
        "",
        "## 跨届跨载体零样本迁移",
        "",
        "只在 ICLR 2023 主队列有评分的论文上训练并锁定系数，再预测 ICLR 2025 的 13 篇原生 PDF。两组 alpha 原样列报。",
    ]
    table(
        lines,
        ["深度", "模型与 alpha", "训练 N", "测试 N", "ρ_mean", "ρ_one", "录拒 AUC"],
        [
            (a, m, v["training_n"], v["test_n"], *[ci(v["metrics"][k]) for k in KEYS[:3]])
            for a, zz in e["transfer"].items()
            for m, v in zz.items()
            if v.get("metrics")
        ],
    )
    for name, c in e["cohorts"].items():
        lines += [
            "",
            f"## 维度与风险 · {LABELS[name]}",
            "",
            "下列为 r1。风险单轴相关将 none/minor/major 编为 0/1/2，剔除无法判读的 uncertain。单调性按 Reject、Poster、Spotlight、Oral 的有观测档次依次检查。",
        ]
        if "paired_risk_and_value" in c and c["paired_risk_and_value"]["n"]:
            pair = c["paired_risk_and_value"]
            lines += [
                "",
                f"共同有效 {pair['n']} 篇，至少一轴 major 的比例从 medium 的 {pct(pair['historical_B']['any_major'])} 变为 high 的 {pct(pair['current']['any_major'])}。原创性均值从 {num(pair['historical_B']['dimensions']['originality'], 2)} 变为 {num(pair['current']['dimensions']['originality'], 2)}。",
            ]
        table(
            lines,
            ["深度", "指标", "对人类均分 ρ", "Oral", "Spotlight", "Poster", "Reject", "单调"],
            [
                (
                    a,
                    d,
                    ci(z["dimensions"][d]["rho_mean"])
                    if d in DIMS
                    else ci(c["scores"][a][d]["rho_mean"]),
                    *[num(z["tier_means"][t][d], 2) for t in TIER],
                    {True: "是", False: "否", None: "—"}[z["monotone_over_observed_tiers"][d]],
                )
                for a, z in c["calibration"].items()
                for d in (*DIMS, "equal", "direct")
            ],
        )
        table(
            lines,
            ["深度", "风险轴", "none", "minor", "major", "uncertain", "对人类均分 ρ（N）"],
            [
                (
                    a,
                    x,
                    *[
                        fraction(z["counts"][lv], c["calibration"][a]["scored"])
                        for lv in ("none", "minor", "major", "uncertain")
                    ],
                    ci(z["rho_mean"]) + f" ({z['rho_mean']['n']})",
                )
                for a, q in c["calibration"].items()
                for x, z in q["risks"].items()
            ],
        )
    lines += [
        "",
        "## 40 篇独立重跑",
        "",
        "MPAD 是同一篇两轮评分的平均绝对差。SEM 为两轮分差平方均值除以二后开方，单次测量的 95% 半宽取 1.96 × SEM。K2−K1 比较相同稿件的两轮均分与其 r1。",
    ]
    stab = e["cohorts"]["main"]["stability"]
    if not part:
        old, new = (stab[a]["equal"] for a in ("medium", "high"))
        lines += [
            "",
            f"七维等权分的 MPAD 从 {num(old['mean_absolute_difference'])} 变为 {num(new['mean_absolute_difference'])}，两轮相关从 {num(old['rho']['value'])} 变为 {num(new['rho']['value'])}。high 两轮取均值后的 Δρ_mean 为 {ci(new['gain']['rho_mean'])}，ΔAUC 为 {ci(new['gain']['auc'])}。",
        ]
    table(
        lines,
        [
            "深度",
            "读法",
            "两轮有效",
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
                m,
                z["paired"],
                num(z["mean_absolute_difference"]),
                pct(z["jump_ge_1"]["fraction"])
                + " ["
                + ", ".join(pct(x) for x in (z["jump_ge_1"]["wilson95"] or []))
                + "]",
                pct(z["jump_ge_0_5"]["fraction"]),
                num(z["SEM"]),
                num(z["halfwidth95"]),
                ci(z["rho"]),
                ci(z["gain"]["rho_mean"]),
                ci(z["gain"]["auc"]),
            )
            for a, zz in stab.items()
            for m, z in zz.items()
        ],
    )
    s["stability_equal"] = {
        a: {k: x for k, x in zz["equal"].items() if k != "per_paper"} for a, zz in stab.items()
    }
    lines += [
        "",
        "## 正文引文审计",
        "",
        "原样通过要求短引在指定块中逐字唯一出现。规范化以相同方式处理该块和短引，先做 Unicode NFKC，再将连续空白折叠成单个空格。两种检查均保留块号和唯一性要求。严格全篇还要求每一条短引都能定位至主体或附录。规范化只参与诊断，全部主成绩沿用原有保分规则。",
    ]
    table(
        lines,
        ["队列", "深度", "轮次", "原样块内命中", "规范化块内命中", "原样严格全篇", "规范化严格全篇"],
        [
            (
                LABELS[n],
                a,
                r,
                fraction(z["modes"]["raw"]["exact"], z["quotes"]),
                fraction(z["modes"]["nfkc_whitespace"]["exact"], z["quotes"]),
                fraction(z["modes"]["raw"]["strict_papers"], z["papers"]),
                fraction(z["modes"]["nfkc_whitespace"]["strict_papers"], z["papers"]),
            )
            for n, c in e["cohorts"].items()
            for a, rr in c["quotes"].items()
            for r, z in rr.items()
            if z["papers"]
        ],
    )
    for a, rr in e["cohorts"]["pdf"]["quotes"].items():
        z = rr["r1"]
        recovered = z["recovery"]
        if z["quotes"]:
            f = z["quotes"] - z["modes"]["raw"]["exact"]
            lig = recovered.get("ligatures_alone", 0) + recovered.get("ligatures_and_whitespace", 0)
            paper_fail = z["papers"] - z["modes"]["raw"]["strict_papers"]
            lines += [
                "",
                f"原生 PDF · {a} 首轮共有 {f} 条短引原样失配。其中仅折叠空白即可恢复 {recovered.get('whitespace_suffices', 0)} 条，需要展开连字才能恢复 {lig} 条，需要其他 NFKC 变换 {recovered.get('other_nfkc_required', 0)} 条。原样严格全篇未过 {paper_fail} 篇，规范化后仍有 {z['papers'] - z['modes']['nfkc_whitespace']['strict_papers']} 篇未过。",
            ]
            att = z["paper_attribution"]
            lines += [
                f"在这 {paper_fail} 篇原样未过稿中，规范化恢复了 {att['rescued_by_nfkc_whitespace']} 篇，其中 {att['ligature_needed_and_sufficient_with_whitespace']} 篇的恢复需要展开连字。规范化后，有 {att['normalized_all_exact_but_outside_body_or_appendix']} 篇的短引全部命中指定块，但至少一条位于主体或附录以外，另有 {att['normalized_still_has_block_miss']} 篇仍有块内失配。"
            ]
    lines += [
        "",
        "## 六篇指定案例",
        "",
        "名次按七维等权分从高到低计算，并列取平均。队列名次以该臂有效评分为分母。名次上升数则取两臂均有效的同一批论文，正数为上升。",
    ]
    if not part:
        cases = e["cases"]
        oral = cases[1]["reads"]["high"]
        poster = cases[3]["reads"]["high"]
        reject = cases[4]["reads"]["high"]
        lines += [
            "",
            f"在 high 下，Oral 稿 {cases[1]['blind_id'][:8]} 排第 {num(oral['rank'], 1)}/{oral['rank_n']}。2025 年的 Poster 稿 {cases[3]['blind_id'][:8]} 排第 {num(poster['rank'], 1)}/{poster['rank_n']}，拒稿 {cases[4]['blind_id'][:8]} 排第 {num(reject['rank'], 1)}/{reject['rank_n']}。",
        ]
    table(
        lines,
        [
            "盲号",
            "队列 / 档次",
            "人类均分",
            "medium 等权 / 直接",
            "high 等权 / 直接",
            "medium 名次",
            "high 名次",
            "共同 N",
            "等权变化",
            "共同名次上升数",
        ],
        [
            (
                c["blind_id"][:8],
                LABELS[c["cohort"]] + " / " + c["tier"],
                num(c["human_mean"], 2),
                *[
                    num(q["scores"]["equal"]) + " / " + num(q["scores"]["direct"], 0)
                    if q["scores"]
                    else q["state"]
                    for q in (c["reads"]["medium"], c["reads"]["high"])
                ],
                *[
                    f"{num(q['rank'], 1)}/{q['rank_n']}" if q["rank"] is not None else "—"
                    for q in (c["reads"]["medium"], c["reads"]["high"])
                ],
                c["common_n"],
                num(c.get("equal_delta")),
                num(c.get("rank_gain_common"), 1),
            )
            for c in e["cases"]
        ],
    )
    lines += [
        "",
        "## 复算与证据",
        "",
        f"锁定队列 SHA-256 为 `{dry['roster_sha256']}`。对每个 high 报文还原四个允许变动的字段后，重算的字节哈希与该轮 Stage 1B 实发回执完全一致。逐一核验的原图输入共 {dry['image_instances']:,} 次。medium 的输出上限为 5,632，high 为 10,240。此上限及新请求、缓存标识是协议中已声明的附带变动。",
        "",
        "离线复算命令为 `.venv/bin/python -B -m evaluation.fulltext_ruler.stage2.depth evaluate`。将末项换成 `verify` 可核对官方用量、原始回执与独立排名计算。",
        "",
        "[逐笔账单](billing-reconciliation.json) · [完整评测](evaluation.json) · [固定报文清单](request-manifest.json) · [主张绑定](claims-bindings.json) · [免费计数](preflight.json) · [金丝雀](canary.json) · [引文审计](audit/citations.json) · [单测](tests.log)",
    ]
    put("report.md", ("\n".join(lines) + "\n").encode())
    save("summary.json", s)
