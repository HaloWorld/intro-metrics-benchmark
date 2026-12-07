"""Render the Chinese comparison report solely from verified local result archives."""

import argparse
import json
from statistics import fmean
from files import read_rows, write_bytes
from formal import folder
from pilot import DIMS

NAMES = {"structured": "结构化引言", "direct": "黑盒直读", "human": "早期人类均分"}
TIERS = {0: "Poster", 1: "Spotlight", 2: "Oral"}
DESCS = ["相对前作的推进", "机制与旧权衡", "主张与证据", "问题分量与杠杆"]


def pct(v):
    return f"{100 * v:.1f}%"


def pp(v):
    return f"{100 * v:+.1f}"


def interval(a, fmt=pct):
    return " 至 ".join(fmt(x) for x in a)


def read(path):
    return json.loads(path.read_bytes())


def save(path, lines):
    write_bytes(path, ("\n".join(lines) + "\n").encode())


def verdict(d):
    if d["ci"][0] > 0:
        return "结构化评分在这批论文上胜过黑盒直读。"
    if d["ci"][1] < 0:
        return "结构化评分在这批论文上落后于黑盒直读。"
    return (
        "这批论文还分不出哪一种读法更准。没有预设可容忍的差距，也无法据此认定两者等效。"
    )


def compare_report(edition):
    base = folder(edition)
    x = read(base / "results.json")
    pan = x["panels"]
    comp = pan["models"]
    three = pan["all_three"]
    out = [
        "# "
        + (
            "ICLR 2026 同批正式对决"
            if edition == "iclr-2026"
            else "NeurIPS 2021 外部三档验证"
        ),
        "",
    ]
    if not comp.get("scores"):
        save(
            base / "report.md",
            out + ["两条线的共同有效论文未覆盖全部预设档位，宏平均排对率无法估计。"],
        )
        return
    d = comp["differences"]["structured-direct"]
    out += [
        f"相同的 {comp['n']} 篇上，结构化排对率为 **{pct(comp['scores']['structured']['value'])}**，黑盒为 **{pct(comp['scores']['direct']['value'])}**。相差 **{pp(d['value'])} 个百分点**，95% 区间为 {interval(d['ci'], pp)} 个百分点。{verdict(d)}",
        "",
    ]
    if three.get("scores"):
        h = three["differences"]["human-structured"]
        out += [
            f"三条线共同有效 {three['n']} 篇，人类早期分排对率为 {pct(three['scores']['human']['value'])}。人类比结构化高 {pp(h['value'])} 个百分点（95% 区间 {interval(h['ci'], pp)}）。人类看过全文，评审意见也参与了最终决定。",
            "",
        ]
    out += [
        "| 比较口径 | 方法 | 篇数 | 排对率 | 95% 区间 | 全部取稿位置的缺测界限 |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for key, title in (
        ("structured", "单独计分"),
        ("direct", "单独计分"),
        ("human", "单独计分"),
        ("models", "两模型同篇"),
        ("all_three", "三线同篇"),
    ):
        p = pan[key]
        for k, v in p["scores"].items():
            out.append(
                f"| {title} | {NAMES[k]} | {p['n']} | {pct(v['value'])} | {interval(v['ci'])} | {interval(v['missing_bounds'])} |"
            )
    if edition == "iclr-2026":
        f = x["human_entire_edition"]
        out += [
            "",
            f"原全届的人类早期锚点是 {f['n']:,} 篇、{pct(f['value'])}（{interval(f['ci'])}）。旧黑盒的 66.6% 来自原扩样的 262 篇有效稿。正文里的配对差值只使用两种读法共同有效的论文。",
            "",
            "为复现旧黑盒，本轮逐字重用了原扩样的匿名引言。266 份原稿中有 92 份来自 2025 年 11 月 17 日存档，174 份来自 12 月 16 日或 24 日存档。它们都在最终决定前留下，但与 11 月 12 日附件索引不同，无法证明是 9 月送审的首版。个案中的“引言已有”描述模型实际收到的版本。早期审稿人可能看到了更早的版本。",
        ]
    out += [
        "",
        "## 分档表现与缺测",
        "",
        "| 高档与低档 | 有效跨档对 / 全部跨档对 | 结构化 | 黑盒 | 配对差值与 95% 区间（百分点） |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for r in comp["tier_pairs"]:
        t = r["differences"]["structured-direct"]
        out.append(
            f"| {TIERS[r['high']]} 与 {TIERS[r['low']]} | {r['observed_pairs']:,} / {r['all_pairs']:,} | {pct(r['scores']['structured']['value'])} | {pct(r['scores']['direct']['value'])} | {pp(t['value'])}（{interval(t['ci'], pp)}） |"
        )
    common = [
        r
        for r in read_rows(base / "paper_results.jsonl.gz")
        if r["status"] == "included"
        and r["structured"] is not None
        and r["direct"] is not None
    ]
    spreads = []
    for name in ("structured", "direct"):
        ties = fmean(
            p["scores"][name]["ties"] / p["observed_pairs"] for p in comp["tier_pairs"]
        )
        spreads.append(
            f"{NAMES[name]}分出了 {len({r[name] for r in common})} 个不同总分，异档平局率为 {pct(ties)}"
        )
    out += [
        "",
        "。".join(spreads) + "。三档会议的平局率也对各档对等权平均。",
        "",
        "各档对等权，平局给半分。区间按论文在各档内配对重抽样 9,999 次。缺测界限给每个未知档对分别按全错、全对计算。在两模型同篇口径下，把缺测也计入后的差值界限为 "
        + interval(d["missing_bounds"], pp)
        + " 个百分点。",
        "",
        "| 读者 | 登记位置 | 有原答 | 有效 | 自报认出 | 自报不可读 | 引文未通过 | 格式未通过 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for k, c in x["coverage"].items():
        out.append(
            f"| {NAMES[k]} | {c['positions']} | {c['responses']} | {c['valid']} | {c['recognized']} | {c['unusable']} | {c['quote_failed']} | {c['format_failed']} |"
        )
    out += [
        "",
        "同一篇可能同时符合多个缺测原因。缺稿位置不以候补稿替换。",
        "",
        "## 哪些配对改对，哪些改错",
        "",
        "| 方法变化 | 完整改对 | 改善半分 | 不变 | 退步半分 | 完整改错 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, c in three.get("pair_changes", {}).items():
        a, b = name.split("-")
        out.append(
            f"| 从{NAMES[b]}到{NAMES[a]} | {c['1']:,} | {c['0.5']:,} | {c['0']:,} | {c['-0.5']:,} | {c['-1']:,} |"
        )
    if edition == "iclr-2026":
        pair = read(base / "pair_diagnosis.json")
        out += [
            "",
            "下表是在三线共同有效稿里，每个档对用 Oral 的分项分减去 Poster。正数表示该项把 Oral 放在前面。它解释哪些项伴随改对或改错，无法从中估计调权会带来多少收益。",
            "",
            "| 结构化相对黑盒 | 对数 | " + " | ".join(DESCS) + " |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for k, title in (
            ("improved", "排得更好"),
            ("worsened", "排得更差"),
            ("same", "相同"),
        ):
            if k not in pair:
                continue
            r = pair[k]
            out.append(
                f"| {title} | {r['pairs']:,} | "
                + " | ".join(f"{r['mean_dimension_difference'][t]:+.2f}" for t in DIMS)
                + " |"
            )
        if (base / "case_notes.json").exists():
            notes = read(base / "case_notes.json")
            from collections import Counter

            counts = Counter(r["visibility"] for r in notes)
            out += [
                "",
                "## 逐篇查到的差距",
                "",
                f"按登记规则选出 {len(notes)} 个高分歧个案。"
                + "、".join(f"{k} {v} 篇" for k, v in counts.items())
                + "。这些是有意选出的代表，不能把个案比例当成整段差距的占比。",
            ]
            for n, sel in zip(notes, x["case_selection"], strict=True):
                a, b = sel["direction"].split("-")
                out += [
                    "",
                    f"### {n['id']}（{TIERS[sel['grade']]}，{NAMES[a]}相对{NAMES[b]}占优）",
                    "",
                    f"**{n['visibility']}。** {n['explanation']}",
                    "",
                    f"引言原句 “{n['intro_quote']}”",
                ]
                if n.get("review_quote"):
                    out += [
                        "",
                        f"早期评语 “{n['review_quote']}” [审稿原帖](https://openreview.net/forum?id={n['id']}&noteId={n['review_id']})",
                    ]
                if n.get("page_quote"):
                    out += ["", f"匿名原稿第 {n['page']} 页 “{n['page_quote']}”"]
        if (base / "scope_audit.json").exists():
            sc = read(base / "scope_audit.json")
            out += [
                "",
                "## ③ 范围词事后抽查",
                "",
                f"独立读者按预登记哈希抽查 {sc['n']} 篇，覆盖 {sc['counts'].get('covered', 0)} 篇、漏圈 {sc['counts'].get('omitted', 0)} 篇，其余 {sc['n'] - sc['counts'].get('covered', 0) - sc['counts'].get('omitted', 0)} 篇无法核实。此项只解释失败方式，全部正式分数保留。[逐篇抽查](scope_audit.json)",
            ]
    else:
        out += [
            "",
            "这届论文较早公开。自报认出会弃权，未报认出仍可能接触过相同工作。旧论文覆盖和主动弃权会影响本届结果的推广。",
        ]
    out += [
        "",
        "[逐篇结果](paper_results.jsonl.gz) · [完整统计和分母](results.json) · [输入与提示词指纹](lock.json) · [复现命令](../reproduce.md)",
    ]
    save(base / "report.md", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("edition", choices=["iclr-2026", "neurips-2021"])
    compare_report(ap.parse_args().edition)
