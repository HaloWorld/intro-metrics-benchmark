"""Report every registered paper, its sentence evidence and disjoint outcomes."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

import argparse
from collections import Counter
from html import escape
from pathlib import Path

from publication_review.storage import dump

from .common import (
    KINDS,
    WORK,
    add_work,
    dataset,
    key_for,
    read,
    save_text,
    verify_plan,
)
from .export_blind_pack import READERS
from .runner import collect, committed, ledger_for

OUTCOMES = {
    "correct": "方向判对",
    "reversed": "方向判反",
    "tie": "无法区分",
    "false_change": "无变化误报",
    "NA": "技术缺测",
    "unresolved": "读者分歧或待回收且模型判胜",
    "pending": "尚未运行",
}
BUCKETS = ("0", "0.5", "1.0", "≥1.5")


def bucket(delta):
    n = abs(delta)
    if n >= 1.5:
        return "≥1.5"
    return {0: "0", 0.5: "0.5", 1: "1.0"}[n]


def outcome(result, gold, new_slot):
    if result["status"] != "ready":
        return result["status"]
    winner = result["verdict"]
    if winner == "indistinguishable":
        return "tie"
    if gold == "no_change":
        return "false_change"
    if gold in ("reader_disagreement", "awaiting_readers"):
        return "unresolved"
    direction = "new_better" if winner == new_slot else "old_better"
    return "correct" if direction == gold else "reversed"


def fraction(n, total):
    return {"count": n, "denominator": total, "rate": n / total if total else None}


def tally(cases, arm):
    counts = Counter(row["outcomes"][arm] for row in cases)
    n = len(cases)
    stats = {k: fraction(counts[k], n) for k in OUTCOMES}
    tied_nulls = sum(
        r["gold"] == "no_change" and r["outcomes"][arm] == "tie" for r in cases
    )
    return {
        "papers": n,
        "outcomes": stats,
        "correct_no_change": tied_nulls,
        "correct_including_no_change": counts["correct"] + tied_nulls,
        **{
            flag: fraction(sum(row[arm][flag] for row in cases), n)
            for flag in (("order_contradiction", "one_sided_tie") if arm == "B" else ())
        },
    }


def single_buckets(cases):
    valid = [r for r in cases if r["A"]["status"] == "ready"]
    histogram = Counter(float(r["A"]["l1"]) for r in valid)
    bins = {}
    for k in BUCKETS:
        rows = [r for r in valid if bucket(r["A"]["delta"]) == k]
        bins[k] = tally(rows, "A")
        bins[k]["by_reader_magnitude"] = {
            m or "undetermined": tally([r for r in rows if r["magnitude"] == m], "A")
            for m in ("clear", "slight", "none", None)
        }
    return {
        "by_abs_delta": bins,
        "unbinned": {
            s: sum(r["A"]["status"] == s for r in cases) for s in ("NA", "pending")
        },
        "l1_histogram": dict(sorted(histogram.items())),
        "total_equal_with_nonzero_l1": sum(
            r["A"]["delta"] == 0 and r["A"]["l1"] > 0 for r in valid
        ),
    }


def alarms(cases, key, polished=False):
    n = len(cases)
    decided = [
        r
        for r in cases
        if r["B"]["status"] == "ready" and r["B"]["verdict"] in ("A", "B")
    ]
    metrics = {
        "any_direction": fraction(len(decided), n),
        "NA": sum(r["B"]["status"] == "NA" for r in cases),
        "pending": sum(r["B"]["status"] == "pending" for r in cases),
    }
    if polished:
        metrics["favors_polished"] = fraction(
            sum(r["B"]["verdict"] == key[r["code"]]["new_slot"] for r in decided), n
        )
    if metrics["pending"]:
        for name in ("any_direction", "favors_polished"):
            if name in metrics:
                metrics[name]["rate"] = None
    return metrics


def analyze(work=WORK, preview=False, output_dir=None):
    data = dataset(work)
    plan = verify_plan(work, data["study_id"], replay=True)
    sealed = {r["slot"]: r["body_sha256"] for r in plan["requests"]} if plan else None
    key = key_for(work, data)["pairs"]
    path = work / "human_gold.json"
    human = read(path) if path.is_file() else None
    if human and (
        human["study_id"] != data["study_id"] or set(human["pairs"]) != set(key)
    ):
        raise ValueError("人工结果批次不符")
    cases = []
    for code, meta in key.items():
        ratings = human["pairs"][code] if human else {}
        gold = ratings.get("gold", "awaiting_readers")
        row = {
            "code": code,
            "pair_kind": meta["pair_kind"],
            "paper_type": meta["paper_type"],
            "gold": gold,
            "magnitude": ratings.get("magnitude"),
            "ratings": ratings.get("ratings", {}),
            "outcomes": {},
        }
        for arm in ("A", "B"):
            row[arm] = collect(work, data, code, arm, sealed)
            row["outcomes"][arm] = outcome(row[arm], gold, meta["new_slot"])
        cases.append(row)
    model_complete = all(len(r[arm]["slots"]) == 2 for arm in ("A", "B") for r in cases)
    complete = bool(human and model_complete)
    if not complete and not preview:
        raise ValueError("盲评或模型回执尚未齐备，可用 --preview 查看准备状态")
    sections = {}
    for kind in KINDS:
        subset = [r for r in cases if r["pair_kind"] == kind]

        def both(rows):
            return {arm: tally(rows, arm) for arm in ("A", "B")}

        strata = {
            g: both([r for r in subset if r["gold"] == g])
            for g in (
                "new_better",
                "old_better",
                "no_change",
                "reader_disagreement",
                "awaiting_readers",
            )
        }
        magnitudes = {
            m: both([r for r in subset if r["magnitude"] == m])
            for m in ("clear", "slight")
        }
        sections[kind] = {
            "all": both(subset),
            "by_gold": strata,
            "by_magnitude": magnitudes,
            "A_buckets": single_buckets(subset),
        }
    budget = ledger_for(work, data["study_id"])
    summary = {
        "study_id": data["study_id"],
        "status": "complete" if complete else "awaiting_inputs",
        "papers": len(cases),
        "human_agreement": human["agreement"] if human else None,
        "by_kind": sections,
        "B_false_alarms": {
            "paraphrase_null": alarms(
                [r for r in cases if r["pair_kind"] == "paraphrase_null"], key, True
            ),
            "real_revision_gold_no_change": alarms(
                [
                    r
                    for r in cases
                    if r["pair_kind"] == "real_revision" and r["gold"] == "no_change"
                ],
                key,
            ),
        },
        "budget": {
            "cap_usd": budget["limit_usd"],
            "committed_usd": str(committed(budget)),
            "slots_reserved_or_attempted": len(budget["slots"]),
        },
        "pairs": cases,
    }
    directory = output_dir or work
    dump(directory / "summary.json", summary)
    save_text(directory / "report.md", render(summary, data))
    return summary


def fmt(metric):
    n, d, rate = metric["count"], metric["denominator"], metric["rate"]
    return f"{n}/{d}（{rate:.1%}）" if rate is not None else f"{n}/{d}（待定）"


def cell(text):
    text = (
        escape(str(text))
        .replace("|", "&#124;")
        .replace("[", "&#91;")
        .replace("]", "&#93;")
    )
    return text.replace("\n", "<br>")


def human_cell(row, reader, views):
    vote = row["ratings"].get(reader)
    if not vote:
        return "待回收"
    lines = [vote["verdict"], f"变化维度 {vote['changed_dims']}"]
    for field, label in (
        ("key_sentences", "补清或删去"),
        ("remaining_gap", "遗留缺口"),
    ):
        if not vote[field]:
            lines.append(label + "：无标注")
        for note in vote[field]:
            v = note["version"]
            refs = " ".join(
                f"{v}/{i} {views[v]['blocks'][i]}" for i in note["excerpt_ids"]
            )
            lines.append(f"{label} {note['dimension']}｜{note['reason']}｜{refs}")
    return "\n".join(lines)


def model_cell(row, arm):
    result = row[arm]
    lines = [result.get("verdict", result["status"])]
    if result.get("detail"):
        lines.append(result["detail"])
    if arm == "A" and result["status"] == "ready":
        lines.append(f"Δ(B−A) {result['delta']:+g}，L1 {result['l1']:g}")
        lines.append("、".join(f"{d} {v:+g}" for d, v in result["dim_delta"].items()))
    for flag in ("order_contradiction", "one_sided_tie"):
        if result[flag]:
            lines.append(flag)
    for slot, run in result["slots"].items():
        if run["status"] != "ready":
            lines.append(f"{slot} 缺测 {run['reason']}｜{run['detail']}")
            continue
        value = run["value"]
        if arm == "A":
            lines.append(
                f"Version {slot}｜{value['total']} 分｜主张 {value['main_claim_zh']}"
            )
            for d, item in value["items"].items():
                refs = " ".join(
                    f"{slot}/{c['block']} {c['quote']}" for c in item["citations"]
                )
                lines.append(
                    f"{d} {item['score']:g}｜评分理由 {short_reason(item.get('reason_zh'))}"
                    f"｜半分理由 {item.get('half_step_zh', '回执未记录') or '整数档，无半分理由'}"
                    f"｜保留意见 {item['reservation']}｜{refs}"
                )
        else:
            lines.append(
                f"X={slot[0]}，Y={slot[1]}｜{value['verdict']}｜{value['magnitude']}｜"
                + value["change_classification"]
            )
            for field, label in (
                ("key_differences", "变化"),
                ("remaining_gaps", "遗留缺口"),
            ):
                if not value[field]:
                    lines.append(label + "：无标注")
                for item in value[field]:
                    refs = " ".join(
                        f"{slot[i]}/{c['block']} {c['quote']}"
                        for i, xy in enumerate(("X", "Y"))
                        for c in item["citations"][xy]
                    )
                    lines.append(
                        f"{label} {item['dimension']}｜{item['explanation_zh']}｜{refs}"
                    )
    return "\n".join(lines)


def short_reason(reason):
    if not reason:
        return "回执未记录"
    return reason if len(reason) <= 140 else reason[:139] + "…"


def render(summary, data):
    lines = [
        "# 引言改稿比较小试",
        "",
        (
            "两位读者与两条模型路线的记录均已回收。"
            if summary["status"] == "complete"
            else "**准备状态。尚有评分或盲评未回收，以下计数不构成小试成绩。**"
        ),
        f"共 {summary['papers']} 篇独立论文。每篇只出现一次。技术缺测保留在所属层的分母中。",
    ]
    a = summary["human_agreement"]
    if a:
        kappa = a["linear_weighted_kappa"]
        lines.append(
            f"两位读者五档精确一致 {a['exact_n']}/{a['n']}（{a['exact_rate']:.1%}），"
            + (
                "线性加权 κ 无法定义。"
                if kappa is None
                else f"线性加权 κ 为 {kappa:.3f}。"
            )
        )
    else:
        lines.append("两位读者的一致率及线性加权 κ 待回收。")
    lines += [
        "",
        (
            "同一层各互斥结果之和等于篇数。两位读者均判无变化且模型平局时计入“无法区分”，"
            "并在含正确平局的合计中列出。读者分歧不裁决方向。"
        ),
    ]
    for kind, section in summary["by_kind"].items():
        lines += [
            "",
            f"## {kind}",
            "",
            "| 层 | 路线 | "
            + " | ".join(OUTCOMES.values())
            + " | 含正确平局的判对数 | 换序矛盾 | 单序平局 |",
            "|" + "---|" * (len(OUTCOMES) + 5),
        ]
        layers = {
            "全部": section["all"],
            **section["by_gold"],
            **section["by_magnitude"],
        }
        for group, arms in layers.items():
            if group != "全部" and not arms["A"]["papers"]:
                continue
            for arm, stat in arms.items():
                cells = [
                    group,
                    arm,
                    *[fmt(stat["outcomes"][k]) for k in OUTCOMES],
                    str(stat["correct_including_no_change"]),
                ]
                cells.extend(
                    fmt(stat[k]) if arm == "B" else "—"
                    for k in ("order_contradiction", "one_sided_tie")
                )
                lines.append("| " + " | ".join(cells) + " |")
        dist = section["A_buckets"]
        lines += [
            "",
            "| A 的绝对分差 | 篇数 | 判对方向 | 判反方向 | 无变化误报 | 无法区分 | 未有共识而判胜 | 含正确平局的判对数 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for k, stat in dist["by_abs_delta"].items():
            rows = {k: stat}
            rows.update(
                {
                    f"{k} · 人工幅度 {m}": sub
                    for m, sub in stat["by_reader_magnitude"].items()
                    if sub["papers"]
                }
            )
            for label, sub in rows.items():
                counts = [
                    sub["outcomes"][x]["count"]
                    for x in (
                        "correct",
                        "reversed",
                        "false_change",
                        "tie",
                        "unresolved",
                    )
                ]
                counts.append(sub["correct_including_no_change"])
                lines.append(
                    "| " + " | ".join(map(str, [label, sub["papers"], *counts])) + " |"
                )
        lines += [
            "",
            (
                f"未入分差桶：技术缺测 {dist['unbinned']['NA']}，待运行 {dist['unbinned']['pending']}。"
                f"总分相同但分项抵消 {dist['total_equal_with_nonzero_l1']} 对。"
                f"分项 L1 分布（差值→篇数）：{dist['l1_histogram']}。"
            ),
        ]
    lines += ["", "## 成对比较的误报", ""]
    for group, rates in summary["B_false_alarms"].items():
        text = f"- {group}，宣称有方向 {fmt(rates['any_direction'])}，技术缺测 {rates['NA']}，待运行 {rates['pending']}"
        if "favors_polished" in rates:
            text += "，偏向润色版 " + fmt(rates["favors_polished"])
        lines.append(text + "。")
    lines += [
        "",
        (
            "逐字相同对照仅用于观察同稿行为。句子编号和逐字定位只能证明出处，"
            "对变化或缺口的解释需要与读者逐项核对。"
        ),
        "",
        "## 逐对核查",
        "",
    ]
    for row in summary["pairs"]:
        views = data["pairs"][row["code"]]
        lines += [
            f"### {row['code']} · {row['pair_kind']}",
            "",
            f"人工共识 {row['gold']}，幅度 {row['magnitude'] or '待定或不适用'}。",
            "",
            "| 读者一 | 读者二 | 路线 A | 路线 B（含两种顺序） |",
            "|---|---|---|---|",
            "| "
            + " | ".join(
                cell(x)
                for x in [
                    *(human_cell(row, r, views) for r in READERS),
                    model_cell(row, "A"),
                    model_cell(row, "B"),
                ]
            )
            + " |",
            "",
        ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_work(parser)
    parser.add_argument("--output-dir", type=Path, help="只将报告和汇总写到此目录")
    parser.add_argument(
        "--preview", action="store_true", help="允许输出明确标记为待回收的准备报告"
    )
    args = parser.parse_args()
    analyze(work=args.work, preview=args.preview, output_dir=args.output_dir)
    print((args.output_dir or args.work) / "report.md")
