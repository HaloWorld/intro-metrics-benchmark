"""Produce an audit report without consulting the held-out pools or sending requests."""

import numpy as np

from publication_review.model import canonical, sha
from publication_review.references import read_profiles
from publication_review.storage import digest, dump, write_bytes

from .cohorts import WORK, read, seal
from .diagnostics import dimension_diagnostics, evidence_study, k_study
from .protocol import reject_duplicate_responses
from .statistics import B, Panel, external, stability, vector


def claim_adjudication(work, papers):
    rows = {}
    for p in papers:
        a, b = (p["scores"].get(s, {}) for s in ("r1", "r2"))
        if a.get("status") != "valid" or b.get("status") != "valid":
            continue
        x, y = (r["pack"]["main_claim_zh"] for r in (a, b))
        if x == y:
            continue
        code = sha(canonical([p["id"], x, y]))
        rows[code] = {"paper": p["id"], "claims": [x, y]}
    ballot = {
        k: {"claims": v["claims"], "same": None, "reason": ""} for k, v in rows.items()
    }
    seal(work / "claim-review-template.json", ballot)
    path = work / "claim-review.json"
    if not path.exists():
        return {}, len(rows)
    filled = read(path)
    if set(filled) != set(rows):
        raise ValueError("主张复核名单不同")
    votes = {}
    for k, row in filled.items():
        if (
            row["claims"] != rows[k]["claims"]
            or type(row["same"]) is not bool
            or not row["reason"].strip()
        ):
            raise ValueError("主张语义复核缺标签、说明或引文有变")
        votes[rows[k]["paper"]] = row["same"]
    return votes, 0


def band(p):
    total = vector(p, "r1")[0]
    return (
        "Run1缺测"
        if not np.isfinite(total)
        else ("<7.5" if total < 7.5 else ("7.5–<8.5" if total < 8.5 else "≥8.5"))
    )


def analyze(work=WORK, draws=B):
    plan = read(work / "request_plan.json")
    results = read(work / "results.json")
    if read(work / "results.lock.json") != {
        "study_id": plan["study_id"],
        "results_sha256": sha(canonical(results)),
        "papers_sha256": digest((work / "papers.json").read_bytes()),
    }:
        raise ValueError("材料或评分结果与封存指纹不符")
    if set(results) != {s["custom_id"] for s in plan["slots"]}:
        raise ValueError("分析缺少登记槽位")
    reject_duplicate_responses(results)
    papers = read(work / "papers.json")
    lookup = {(p["corpus"], p["id"]): p for p in papers}
    for p in papers:
        p["scores"] = {}
    for s in plan["slots"]:
        r = results[s["custom_id"]]
        if any(r[k] != s[k] for k in ("corpus", "paper_id", "slot", "custom_id")):
            raise ValueError("回执槽位错配")
        lookup[r["corpus"], r["paper_id"]]["scores"][r["slot"]] = r
    groups = {c: [p for p in papers if p["corpus"] == c] for c in ("screen", "ccf_dev")}
    sub = [p for p in groups["screen"] if p["id"] in plan["subset"]]
    votes, pending = claim_adjudication(work, sub)
    hist = next(p["total_histogram"] for p in read_profiles() if p["id"] == "accepted")
    strata = {
        "all": papers,
        **groups,
        "screen/accepted": [p for p in groups["screen"] if p["tier"] != "Reject"],
    }
    for pop, group in [("all", papers), *groups.items()]:
        for key, value in [
            ("type", lambda p: p["type"]),
            ("carrier", lambda p: p["carrier"]),
            ("Run1-band", band),
        ]:
            for v in sorted({value(p) for p in group}):
                strata[f"{pop}/{key}/{v}"] = [p for p in group if value(p) == v]
    info = {
        "stage": "stage1",
        "study_id": plan["study_id"],
        "bootstrap_replicates": draws,
        "claim_pairs_awaiting_semantic_review": pending,
        "budget": read(work / "budget.json"),
        "stage0": read(work / "stage0.json"),
        "stability": {k: stability(Panel(g, draws), hist) for k, g in strata.items()},
        "external": {k: external(g, draws) for k, g in groups.items()},
        "K3": k_study(groups["screen"], draws),
        "evidence": evidence_study(sub, draws, votes),
        "dimensions": {k: dimension_diagnostics(g, draws) for k, g in groups.items()},
    }
    dump(work / "summary.json", info)
    write_bytes(work / "report.md", render(info).encode())
    return info


def fmt(v):
    return "待定" if v is None else f"{v:.4g}"


def render(result):
    lines = [
        "# 冻结 V1 引言评分可靠性体检",
        "",
        f"按论文分层配对重采样 {result['bootstrap_replicates']:,} 次。各指标同时列出 95% 区间和缺测保守界。",
        "",
    ]

    def table(title, obj):
        lines.extend(["### " + title, ""])
        cov = obj.get("coverage", {})
        if cov:
            counts = cov["missing_papers"]
            lines.append(
                f"登记 {cov['N_registered']} 篇，N_attempted {cov['N_attempted']}，N_valid {cov['N_valid']}。"
                + "、".join(f"{k} {v}" for k, v in counts.items())
                + "。同篇可有多类缺测。"
            )
            lines.append("")
        metrics = obj.get("metrics", {})
        if metrics:
            lines.extend(
                ["| 指标 | 估计 | 95% CI | 缺测保守界 |", "|---|---:|---|---|"]
            )
            for name, v in metrics.items():
                lines.append(
                    f"| {name} | {fmt(v['estimate'])} | {' – '.join(map(fmt, v['ci95']))} | {' – '.join(map(fmt, v['missing_bounds']))} |"
                )
            lines.append("")

    lines.extend(
        [
            "## 单篇重测",
            "",
            "总分满分 16，各维满分 4。百分位横跳以历史录用组中严格低于该分数的比例计算，单位为百分点。L1 按两次四个维度绝对差之和统计。",
            "",
        ]
    )
    for group, obj in result["stability"].items():
        table(group, obj)
    lines.extend(
        [
            "## 群体排序能否复现",
            "",
            "同届内聚合所有可比论文对；同分计半。CCF 跨四年合并，各轮分别估计。配对差只用相应两轮共同有效论文。",
            "",
        ]
    )
    for pop, data in result["external"].items():
        for s, obj in data["rounds"].items():
            for contrast, c in obj["contrasts"].items():
                table(
                    f"{pop} {s} {contrast}（{c['N_valid_pairs']}/{c['N_comparable_pairs']} 对）",
                    {
                        "coverage": c["coverage"],
                        "metrics": {k: c[k] for k in ("AUC", "tie_fraction")},
                    },
                )
        for tier, rows in data["tier_distributions"].items():
            for s, obj in rows.items():
                table(f"{pop} {tier} {s}", obj)
        for key in ("range", "paired_round_differences"):
            for name, obj in data[key].items():
                table(
                    f"{pop} {name}",
                    {"coverage": obj["coverage"], "metrics": {key: obj["metric"]}},
                )
    k = result["K3"]
    lines.extend(
        [
            "## 三次重跑的收益",
            "",
            "K1 表示三个单轮指标的算术平均。K3 的排序直接用同一批共同有效论文计算。单篇只有一组三轮，聚合分的 SEM 和所需 K 属于可检验假设下的推算。底线翻转模型保留四维相关性；61 表示在 K≤60 内未达标。Batch 费用来自回执，Sync 为相同用量折算。",
            "",
        ]
    )
    table("误差、底线与单篇费用", k)
    for c, obj in k["auc"].items():
        table(
            c,
            {
                "coverage": k["coverage"],
                "metrics": {n: (v.get("AUC", v)) for n, v in obj.items()},
            },
        )
    lines.extend(
        [
            "## 证据选择与同证据判档",
            "",
            "冻结证据按主张文本、四组有序原句及范围/结果角色比较。下表将同一篇的证据差与重判差分开；方差占比是论文内两层设计的估计。",
            "",
            f"待盲核的异文主张 {result['claim_pairs_awaiting_semantic_review']} 对。",
            "",
        ]
    )
    for name, obj in result["evidence"].items():
        table(name, obj)
        if "N_valid_within" in obj:
            lines.extend(
                [
                    f"有至少一套完整同证据重判 {obj['N_valid_within']} 篇，原始取证缺测而无法判等 {obj['N_unknown_selection']} 篇。",
                    "",
                ]
            )
    lines.extend(
        [
            "## 分档拥挤与各维信号",
            "",
            "按预登记的描述性规则，最高单档占比 ≥80% 标作近似常数，重复跳半分比例 ≥40% 标作高噪声，AUC 的 95% 下界超过 0.5 标作可区分。",
            "",
        ]
    )
    for pop, ds in result["dimensions"].items():
        for dim, obj in ds.items():
            table(f"{pop} {dim}", obj)
            lines.extend(
                [
                    f"有区分信号的对比 {', '.join(obj['signals_with_lower_CI_above_half']) or '未检出'}。高噪声 {obj['high_noise']}，近似常数 {obj['near_constant']}。",
                    "",
                ]
            )
            for tier, rate in obj["below_2_by_tier"].items():
                table(
                    f"{pop} {dim} {tier}",
                    {
                        "coverage": rate["coverage"],
                        "metrics": {"below_2": rate["metric"]},
                    },
                )
    return "\n".join(lines) + "\n"
