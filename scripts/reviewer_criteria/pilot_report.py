"""Render the offline historical pilot and its human-readable paper-level evidence."""

import json
from collections import Counter
from itertools import combinations
from statistics import median
from files import digest, read_rows, write_bytes
from pilot import DIMS, PILOT, REPORT, inputs

LABELS = ("相对前作的推进", "机制如何解决限制", "主张与依据", "问题分量与推进杠杆")


def render():
    rows = inputs()
    result = json.loads((PILOT / "results.json").read_bytes())
    readings = {r["blind_id"]: r for r in read_rows(PILOT / "readings.jsonl.gz")}
    checks = {r["blind_id"]: r for r in read_rows(PILOT / "papers.jsonl.gz")}
    if list(checks) != list(readings):
        raise ValueError("missing paper-level check")
    panels = [
        "# 历史研发稿逐篇体检",
        "",
        "论文顺序取自评分前锁定的名单。分数顺序为相对推进、机制、依据、问题分量。位置为匿名输入中的 Unicode 字符，左闭右开。",
        "",
    ]
    totals = []
    first_three = []
    counts = {d: Counter() for d in DIMS}
    matched = all_quotes = 0
    for row in rows[: len(readings)]:
        k = row["blind_id"]
        val = readings[k]
        audit = checks[k]
        panels.extend(
            [
                f"## {row['id']}",
                "",
                f"[原始投稿记录](https://openreview.net/forum?id={row['id']}) · 引言指纹 `{row['body_sha256']}`",
                "",
            ]
        )
        if digest(row["body"].encode()) != row["body_sha256"]:
            raise ValueError("unexpected input text")
        if not val["response"]:
            panels.extend(["本篇没有可解析的答卷。", ""])
            continue
        x = val["response"]
        panels.extend(
            [
                x["main_claim_zh"],
                "",
                f"总分 {audit['total'] if audit['valid'] else '缺测'}。认出论文{'是' if x['recognized'] else '否'}，引言不可用{'是' if x['unusable'] else '否'}。",
                "",
            ]
        )
        manual_matches = []
        for d, name in zip(DIMS, LABELS):
            v = x[d]
            panels.extend([f"**{name}　{v['level']} 分**　{v['reason_zh']}", ""])
            if v["missing_zh"]:
                panels.extend(["缺少的证据为" + v["missing_zh"], ""])
            for q, span in zip(v["quotes"], audit["spans"][d], strict=True):
                ok = bool(q.strip()) and row["body"].count(q) == 1
                if (ok != (span is not None)) or (
                    ok and row["body"][span[0] : span[1]] != q
                ):
                    raise ValueError("evidence span mismatch")
                matched += ok
                all_quotes += 1
                manual_matches.append(ok)
                panels.extend(
                    [
                        f"> {q.replace(chr(10), chr(10) + '> ')}",
                        "",
                        f"位置 {span if ok else '未能唯一回指'}。",
                        "",
                    ]
                )
        if audit["valid"] != bool(
            all(manual_matches)
            and audit["format_ok"]
            and not (x["recognized"] or x["unusable"])
        ):
            raise ValueError("validity mismatch")
        if audit["valid"]:
            total = sum(x[d]["level"] for d in DIMS)
            if total != audit["total"]:
                raise ValueError("paper total mismatch")
            totals.append(total)
            first_three.append(total - x["leverage"]["level"])
            for d in DIMS:
                counts[d][x[d]["level"]] += 1
    pairs = list(combinations(totals, 2))
    initial_ties = sum(a == b for a, b in combinations(first_three, 2))
    ties = sum(a == b for a, b in pairs)
    if (len(pairs), ties, matched, all_quotes) != (
        result["all_pairs"],
        result["tied_pairs"],
        result["quote_matches"],
        result["quotes"],
    ):
        raise ValueError("independent enumeration disagrees")
    if any([counts[d][i] for i in range(4)] != result["level_counts"][d] for d in DIMS):
        raise ValueError("item counts disagree")
    write_bytes(PILOT / "papers.md", ("\n".join(panels).rstrip("\n") + "\n").encode())
    s = result
    overlap = sum(
        bool(
            r["response"] and r["response"]["recognized"] and r["response"]["unusable"]
        )
        for r in readings.values()
    )
    body = [
        "# 四项引言量表的历史分布体检",
        "",
        f"{s['attempted']} 篇 ICLR 2023 历史研发稿中，{s['valid']} 篇可以计分。总分出现 {s['distinct_totals']} 个取值，{ties}/{len(pairs)} 对打平（{s['tie_rate']:.1%}）。",
        "",
        "## 各项分布",
        "",
        "| 项目 | 0 分 | 1 分 | 2 分 | 3 分 |",
        "|---|---:|---:|---:|---:|",
    ]
    for d, label in zip(DIMS, LABELS):
        body.append(
            "| " + label + " | " + " | ".join(map(str, s["level_counts"][d])) + " |"
        )
    body.extend(
        [
            "",
            "## 总分与平局",
            "",
            "| 总分 | " + " | ".join(map(str, range(13))) + " |",
            "|---|" + "---:|" * 13,
            "| 篇数 | " + " | ".join(map(str, s["total_histogram"])) + " |",
            "",
            f"总分范围 {min(totals)}–{max(totals)}，中位数 {median(totals):g}，样本标准差 {s['sample_sd']:.2f}。最常见的三个总分合计 {s['top3_count']}/{s['valid']} 篇。平局分母只计两篇不同有效稿组成的全部无序对。",
            "",
            f"同一批读数只加前三项时有 {initial_ties}/{len(pairs)} 对平局（{initial_ties / len(pairs):.1%}），再加第④项变为 {ties}/{len(pairs)} 对（{ties / len(pairs):.1%}）。这个核对只描述第四项对已有分数的作用。",
            "",
            "## 原句与格式",
            "",
            f"按全部 {s['attempted']} 篇计算，收到 {s['returned']} 份答卷，格式通过 {s['format_pass']} 份。{s['quote_matches']}/{s['quotes']} 段引文能在匿名引言中逐字符唯一定位；{s['all_quotes_pass']} 篇的全部引文通过。读者标为认出 {s['recognized']} 篇、不可用 {s['unusable']} 篇，两者重合 {overlap} 篇。其余有效稿的四项分数均进入分布。",
            "",
            "## 问题分量的逐篇例子",
            "",
        ]
    )
    notes = json.loads((PILOT / "case_review.json").read_bytes())
    if set(notes["cases"]) != {v["id"] for v in s["cases"]}:
        raise ValueError("case audit roster mismatch")
    for c in s["cases"]:
        n = notes["cases"][c["id"]]
        introduction = next(r["body"] for r in rows if r["id"] == c["id"])
        if introduction.count(n["check_quote"]) != 1:
            raise ValueError("case verification quote does not resolve")
        body.extend(
            [
                f"### {n['topic']}　{c['level']} 分",
                "",
                *["> " + q.replace("\n", "\n> ") for q in c["quotes"]],
                "",
                c["reason"],
                "",
                "核对时另定位的引言原文",
                "",
                "> " + n["check_quote"],
                "",
                n["assessment"]
                + f" [原投稿记录](https://openreview.net/forum?id={c['id']})",
                "",
            ]
        )
    body.extend(
        [
            "## 使用判断",
            "",
            notes["conclusion"],
            "",
            "24 篇正选来自同一历史研发届，排除了参与本轮审稿归纳和原句案例的论文。这批样本只检验量表使用情况。正式效果须另行确认和盲测。",
            "",
            "[四项完整细则](candidate.md) · [逐篇原答及原句](historical_pilot/papers.md) · [复现命令](reproduce.md)",
        ]
    )
    write_bytes(REPORT / "pilot_report.md", ("\n".join(body) + "\n").encode())
    print(
        "verified",
        len(totals),
        "historical totals,",
        len(pairs),
        "pairs and",
        all_quotes,
        "quote checks",
    )


if __name__ == "__main__":
    render()
