"""Fixed reading notes for evidence-based interpretations of deterministically selected extremes."""

import numpy as np

from .data import DIM, ITEMS, NAME, SHORT, case_notes, check


def show_cases(doc, d):
    notes = case_notes()
    groups, counts, shifts, partners = d["cases"]
    policies = (
        "均分 ≥8.5 的拒稿按均分降序。",
        "均分 <6.5 的会议录用稿按均分升序。",
        "至少两轮且极差 ≥1.5 或四维全达 2 的结论翻转，按极差降序。",
        "仅用 V1、V2 各两轮都有效的 51 篇。按各自语料内的两轮均分中秩换算百分位，选降幅与升幅各两篇，并要求存在严格反序对。",
    )
    for idx, (title, grp) in enumerate(
        zip(("高分拒稿", "低分录用", "剧烈跳分", "两版排序反转"), groups)
    ):
        doc.sub(f"{idx + 1}．{title} · {len(grp)} 个案例")
        doc.p(
            policies[idx]
            + f" 符合条件 {counts[idx]} 篇；并列按盲号排序。下列人类均分按篇平均已核实的早期评审，CCF 无对应人类评分。"
        )
        for p in grp:
            label = f"{p.id} · {NAME[p.type]} · {p.edition} {NAME[p.tier]}"
            doc.sub(label)
            human = f"{p.human:.2f}（{len(p.notes)} 份）" if p.notes else "无对应评审"
            doc.p(f"V1 均分 {p.score:.2f}，极差 {p.spread:g}。早期人类均分 {human}。")
            doc.p("首个有效 V1 回执摘出的核心主张为 “" + p.good[0]["pack"]["main_claim_zh"] + "”")
            if idx in (0, 1):
                note, rid, quote = notes["readings"][p.id]
                row = next(r for r in p.notes if r["id"] == rid)
                check(quote in row["text"], "案例评语与对应原文不符")
                doc.p(note)
                doc.p(
                    f"早期评语原句节选 “{quote}”。该评审给 {row['rating']} 分，正文 SHA-256 前缀 {row['text_sha256'][:12]}。"
                )
            elif idx == 2:
                low = min(p.good, key=lambda r: r["total"])
                high = max(p.good, key=lambda r: r["total"])
                diff = np.array(high["dims"]) - low["dims"]
                doc.p(
                    f"最低 {low['slot']} 与最高 {high['slot']} 相差 {p.spread:g} 分。"
                    + "；".join(
                        f"{SHORT[i]} {low['dims'][i]:g} → {high['dims'][i]:g}"
                        for i in range(4)
                        if diff[i]
                    )
                    + "。"
                )
                i = int(np.argmax(abs(diff)))
                dim = DIM[i]
                for r in (low, high):
                    ids = "、".join(f"I{v:04d}" for v in r["pack"]["excerpt_ids"][dim])
                    doc.p(
                        f"{r['slot']} 的{SHORT[i]}引用 {ids}。原判理由摘录 “{r['answer']['judgments'][dim]['reason_zh']}”"
                    )
            else:
                delta, v1, v2, q1, q2 = shifts[p.id]
                other, a, b = partners[p.id]
                doc.p(
                    f"V1 两轮均分 {v1:g}，语料内百分位 {q1:.0%}；V2 两轮均分 {v2:g}，百分位 {q2:.0%}。"
                    f"相对位置移动 {100 * delta:+.1f} 个百分点。与 {other} 构成严格反序，后者两版均分分别为 {a:g}、{b:g}。"
                )
                both = [k for k in ITEMS if "_S" in k and all(r["items"][k] for r in p.vgood)]
                doc.p(
                    "两轮都通过的进阶项有 "
                    + ("、".join(both) or "0 项")
                    + "。"
                    + " 两轮基础分为 "
                    + "／".join(str(r["floor_score"]) for r in p.vgood)
                    + "（满分 8），进阶分为 "
                    + "／".join(str(r["strength_score"]) for r in p.vgood)
                    + "（满分 8）。"
                )
                doc.p(notes["rank_changes"][p.id])
                for r in p.vgood:
                    item = r["answer"]["items"]["S_B2"]
                    doc.p(
                        f"{r['round']} 的 S_B2 {'通过' if item['met'] else '未通过'}。{item['reason_zh']} 引文编号 "
                        + "、".join(item["excerpt_ids"])
                        + "。"
                    )
            rows = []
            for s, r in p.runs.items():
                if r["status"] == "valid":
                    rows.append((s, *[f"{v:g}" for v in r["dims"]], f"{r['total']:g}", "有效"))
                else:
                    rows.append((s, *["—"] * 5, NAME.get(r["status"], r["status"])))
            doc.table(("轮次", *SHORT, "总分", "状态"), rows)
            caveats = [
                (r["slot"], SHORT[i], r["answer"]["reservations_zh"].get(dim) or "原答无保留")
                for r in p.good
                for i, dim in enumerate(DIM)
            ]
            doc.table(("轮次", "维度", "原回执保留意见"), caveats, "逐轮四维保留意见", True)
            if p.v2:
                doc.table(
                    ("核查项", *p.v2.keys()),
                    [
                        (
                            k,
                            *[
                                ("通过" if r["items"][k] else "未过")
                                if r["status"] == "valid"
                                else "缺测"
                                for r in p.v2.values()
                            ],
                        )
                        for k in ITEMS
                    ],
                    "同篇 V2 的 16 项原判",
                    True,
                )
