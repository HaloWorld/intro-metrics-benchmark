"""Recompute the historical distributions, evidence audit and fixed case selection offline."""

from collections import Counter
from itertools import combinations
import json
import re
from math import comb
from statistics import median, stdev

from files import dump, jsonl, write_bytes
from pilot2 import (
    DIMS,
    OLD,
    OUT,
    assess,
    check_verdicts,
    evidence_packets,
    inputs,
    records,
)

LABEL = dict(
    zip(
        DIMS,
        (
            "① 相对前作的推进",
            "② 机制为何解决限制",
            "③ 主张与依据",
            "④ 问题分量与推进杠杆",
        ),
    )
)
EXCLUDED = {
    "recognized": "认出论文",
    "unusable": "标记不可用",
    "format": "格式缺项",
    "quotes": "引文不能唯一回指",
}
VERDICT = {
    "supported": "支持",
    "insufficient": "引文不足",
    "contradicted": "引文相抵触",
}


def paper_results():
    rows = inputs()
    readings = records("score", rows)
    if len(readings) != len(rows):
        raise ValueError("incomplete registered sample")
    packets = evidence_packets(rows, readings)
    evidence = records("evidence", packets)
    if len(evidence) != len(packets):
        raise ValueError("incomplete independent evidence audit")
    verdicts = {}
    for packet in packets:
        ans = evidence[packet["blind_id"]]["response"]
        check_verdicts(packet, ans)
        for paper, item in zip(packet["members"], ans["checks"], strict=True):
            verdicts[paper, packet["dimension"]] = {
                k: item[k] for k in ("reason_zh", "verdict")
            }
    result = []
    for index, r in enumerate(rows, 1):
        key = r["blind_id"]
        ans = readings[key]["response"]
        checks = assess(r, ans)
        reasons = [
            name
            for name, flag in (
                ("recognized", ans["recognized"]),
                ("unusable", ans["unusable"]),
                ("format", not checks["format_ok"]),
                ("quotes", not checks["quote_ok"]),
            )
            if flag
        ]
        items = {}
        for d in DIMS:
            grade = ans["judgments"][d]
            spans = checks["spans"][d]
            for q, span in zip(grade["quotes"], spans, strict=True):
                if span is not None and r["body"][span[0] : span[1]] != q:
                    raise ValueError("quotation failed reverse lookup")
            items[d] = dict(
                reservation=ans["reservations_zh"][d],
                **grade,
                spans=spans,
                audit=verdicts.get((key, d)),
            )
            if (items[d]["audit"] is not None) != checks["valid"]:
                raise ValueError("invalid paper in evidence audit or missing verdict")
        result.append(
            dict(
                index=index,
                blind_id=key,
                id=r["id"],
                claim=ans["main_claim_zh"],
                tiebreak=ans["listed_order_tiebreak"],
                format_ok=checks["format_ok"],
                quote_ok=checks["quote_ok"],
                valid=checks["valid"],
                exclusions=reasons,
                exclusion_reason_zh=ans["exclusion_reason_zh"],
                items=items,
                total=sum(n["level"] for n in items.values())
                if checks["valid"]
                else None,
            )
        )
    return result, len(packets)


def select_cases(papers):
    chosen, used = [], set()

    def add(p, d):
        chosen.append(
            {"index": p["index"], "dimension": d, "level": p["items"][d]["level"]}
        )
        used.add(p["index"])

    for level in (2, 3, 4):
        options = (
            (p, d)
            for d in ("leverage", "advance", "mechanism", "support")
            for p in papers
            if p["index"] not in used and p["items"][d]["level"] == level
        )
        if option := next(options, None):
            add(*option)
    if len(chosen) < 4:
        option = next(
            (
                (p, d)
                for p in papers
                for d in DIMS
                if p["index"] not in used
                and p["items"][d]["level"] >= 3
                and p["items"][d]["audit"]["verdict"] != "supported"
            ),
            None,
        )
        if option:
            add(*option)
    for p in papers:
        if len(chosen) == 4:
            break
        if p["index"] not in used:
            add(p, "leverage")
    return chosen


def summary(papers, packets):
    valid = [p for p in papers if p["valid"]]
    n = len(valid)
    hist = Counter(p["total"] for p in valid)
    profiles = Counter(tuple(p["items"][d]["level"] for d in DIMS) for p in valid)
    identical_profiles = sum(comb(count, 2) for count in profiles.values())
    pairs = comb(n, 2)
    ties = sum(comb(count, 2) for count in hist.values())
    if ties != sum(a["total"] == b["total"] for a, b in combinations(valid, 2)):
        raise ValueError("pair count disagreement")
    levels, aud = {}, {}
    for d in DIMS:
        c = Counter(p["items"][d]["level"] for p in valid)
        levels[d] = [c[i] for i in range(5)]
        aud[d] = {}
        for i in range(5):
            verdicts = Counter(
                p["items"][d]["audit"]["verdict"]
                for p in valid
                if p["items"][d]["level"] == i
            )
            aud[d][i] = {v: verdicts[v] for v in VERDICT}
    reservations = [item["reservation"] for p in papers for item in p["items"].values()]
    one_sentence = sum(
        sum(bool(s.strip("　 \n”’")) for s in re.split(r"[。！？!?]+", r)) == 1
        for r in reservations
    )
    spans = [s for p in papers for item in p["items"].values() for s in item["spans"]]
    hs = [item for p in valid for item in p["items"].values() if item["level"] >= 3]
    selected = select_cases(valid)
    passed_cases = sum(
        papers[c["index"] - 1]["items"][c["dimension"]]["audit"]["verdict"]
        == "supported"
        for c in selected
    )
    gates = dict(
        valid_papers=n >= 20,
        top_grade=n > 0 and all(arr[4] * 10 <= 3 * n for arr in levels.values()),
        spread=all(sum(v > 0 for v in arr) >= 3 for arr in levels.values())
        and len(hist) >= 3,
        ties_strict=pairs > 0 and 100 * ties < 15 * pairs,
        ties_wide=pairs > 0 and 100 * ties < 18 * pairs,
        format=all(p["format_ok"] for p in papers),
        exact=all(s is not None for s in spans),
        high_evidence=bool(hs)
        and all(x["audit"]["verdict"] == "supported" for x in hs),
        cases_covered={c["level"] for c in selected} >= {2, 3, 4},
        cases_supported=bool(selected) and passed_cases == len(selected),
    )
    core = all(value for k, value in gates.items() if k != "ties_strict")
    return dict(
        attempted=len(papers),
        valid=n,
        exclusions=dict(Counter(r for p in papers for r in p["exclusions"])),
        format_pass=sum(p["format_ok"] for p in papers),
        reservations=len(reservations),
        one_sentence_reservations=one_sentence,
        paper_quote_pass=sum(p["quote_ok"] for p in papers),
        quotes=len(spans),
        matched_quotes=sum(s is not None for s in spans),
        level_counts=levels,
        total_histogram=[hist[i] for i in range(17)],
        totals_occupied=len(hist),
        median=median(p["total"] for p in valid) if n else None,
        sample_sd=stdev(p["total"] for p in valid) if n >= 2 else None,
        tied_pairs=ties,
        distinct_profiles=len(profiles),
        identical_profile_pairs=identical_profiles,
        compensating_pairs=ties - identical_profiles,
        all_pairs=pairs,
        audit_packets=packets,
        audit_by_level=aud,
        high_items=len(hs),
        supported_high=sum(x["audit"]["verdict"] == "supported" for x in hs),
        cases=selected,
        supported_cases=passed_cases,
        gates=gates,
        ready=core,
    )


def qblock(q):
    return "> " + q.replace("\n", "\n> ")


def pct(n, den):
    return f"{100 * n / den:.1f}%" if den else "无可计算分母"


def report(papers, s):
    old = json.loads((OLD / "results.json").read_bytes())
    n = s["valid"]
    rate = pct(s["tied_pairs"], s["all_pairs"])
    stage = (
        "满足宽口径参考线，可以讨论正式登记"
        if s["ready"]
        else "尚未过关，继续暂缓正式冻结"
    )
    supported = sum(
        i["audit"]["verdict"] == "supported"
        for p in papers
        if p["valid"]
        for i in p["items"].values()
    )
    lines = [
        "# 第二次五档量表体检",
        "",
        f"**{stage}。** 30 篇新的 ICLR 2023 匿名投稿中，{n} 篇可计分，{s['exclusions'].get('recognized', 0)} 篇被读者认出。总分用了 {s['totals_occupied']} 个取值，{s['tied_pairs']}/{s['all_pairs']} 对论文同分（{rate}）。独立复核支持 {s['supported_high']}/{s['high_items']} 个 3–4 分。",
        "",
        "评分前的本地提交是 `1a35c0a`。从 1,065 篇合格候选中，在 Poster、前 25% 展示档、前 5% 展示档各按固定顺序选 10 篇，锁定后全部尝试。第一批 24 篇及 6 篇候补、历史审稿归纳与案例用稿均已排除。三档等量抽取便于检查高低分的证据，表中比例只用于描述这一批。评分模型只读匿名引言。",
        "",
        "## 四项的分布",
        "",
        "| 项目 | 0 分 | 1 分 | 2 分 | 3 分 | 4 分 | 4 分占比 | 占用档数 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for d in DIMS:
        a = s["level_counts"][d]
        lines.append(
            "| "
            + " | ".join(map(str, [LABEL[d], *a, pct(a[4], n), sum(x > 0 for x in a)]))
            + " |"
        )
    middle = sum(sum(counts[2:4]) for counts in s["level_counts"].values())
    old_middle = sum(sum(counts[2:4]) for counts in old["level_counts"].values())
    lines.extend(
        [
            "",
            f"这批的 {4 * n} 个有效分项里，{middle} 个落在 2 或 3 分（{pct(middle, 4 * n)}）。上批为 {old_middle}/{4 * old['valid']}。2 和 3 在新旧量表中的含义不同，两组计数用来查看打分是否仍然拥挤。",
        ]
    )
    middle_only = [
        LABEL[d][0]
        for d in DIMS
        if [i for i, v in enumerate(s["level_counts"][d]) if v] == [2, 3]
    ]
    if middle_only:
        lines.extend(
            [
                "",
                f"{'、'.join(middle_only)}各自只用到了 2 和 3 两档。①有 {s['level_counts']['advance'][3]}/{n} 篇得到 3 分。顶格比例受到控制，能否拉开普通合格稿和有实质突破的稿件，仍要看中间几档的实际使用。",
            ]
        )
    hist = [(i, v) for i, v in enumerate(s["total_histogram"]) if v]
    lines.extend(
        [
            "",
            "## 总分和平局",
            "",
            "| 总分 | " + " | ".join(str(i) for i, _ in hist) + " |",
            "|---|" + "---:|" * len(hist),
            "| 篇数 | " + " | ".join(str(v) for _, v in hist) + " |",
            "",
            f"从 0–16 的原始和分计算，同分对数为 {s['tied_pairs']}，全部不同论文对数为 {s['all_pairs']}。中位数为 {s['median']}，样本标准差为 {s['sample_sd']:.2f}。"
            if s["sample_sd"] is not None
            else "有效数不足以计算离散度。",
            f"有效稿有 {s['distinct_profiles']} 种四项分数组合。平局中，{s['identical_profile_pairs']} 对连四个分项都相同，另 {s['compensating_pairs']} 对是强项和弱项相抵、相加后同分。",
            f"首轮为 {old['tied_pairs']}/{old['all_pairs']}（{pct(old['tied_pairs'], old['all_pairs'])}），用了 {old['distinct_totals']} 个取值。这是两批不同论文，不能把变化全部归因于换量表。两次体检都没有计算论文分档排对率。",
            "",
            "## 格式、逐字回指与高分证据",
            "",
            f"{s['format_pass']}/{s['attempted']} 篇按顺序填全了保留意见、证据、理由和等级。{s['one_sentence_reservations']}/{s['reservations']} 条保留意见按中文句末标点计为一句。共 {s['matched_quotes']}/{s['quotes']} 个引文片段能在模型实际读到的引言中逐字、唯一定位，{s['paper_quote_pass']}/{s['attempted']} 篇的所有引文都能定位。每篇缺测原因见逐篇表，一篇可有多种原因。",
            "",
            f"有效稿的 {4 * n} 个分项全部另做引文复核，{supported} 项得到支持。每次只给同一维度下不同论文各自的原始选句和档位，隐藏引言其余部分、评分理由、主张、保留意见和出处。复核沿用同一型号，使用新的隔离会话。表中分子是仅凭该项引文即可支持的项数。",
            "",
            "| 项目 | 2 分支持 / 该档 | 3 分支持 / 该档 | 4 分支持 / 该档 |",
            "|---|---:|---:|---:|",
        ]
    )
    for d in DIMS:
        vals = s["audit_by_level"][d]
        cells = [
            f"{vals[i]['supported']}/{sum(vals[i].values())}"
            if sum(vals[i].values())
            else "本档无人"
            for i in (2, 3, 4)
        ]
        lines.append("| " + " | ".join([LABEL[d], *cells]) + " |")
    gaps = [
        (p, d, item)
        for p in papers
        if p["valid"]
        for d, item in p["items"].items()
        if item["level"] >= 3 and item["audit"]["verdict"] != "supported"
    ]
    if gaps:
        lines.extend(
            [
                "",
                f"<details><summary>展开 {len(gaps)} 项高分引文的具体缺口</summary>",
                "",
                "| 序号 | 原评分 | 只看该项选句时的保留 |",
                "|---:|---|---|",
            ]
        )
        for p, d, item in gaps:
            reason = (
                item["audit"]["reason_zh"].replace("|", "&#124;").replace("\n", " ")
            )
            lines.append(
                f"| {p['index']} | {LABEL[d]} · {item['level']} 分 | {reason} |"
            )
        lines.extend(["", "</details>"])
    gates = s["gates"]
    criteria = {
        "valid_papers": "至少 20 篇有效",
        "top_grade": "各项顶格至多 30%",
        "spread": "每项和总分各占至少三个档",
        "ties_strict": "总分平局低于 15%",
        "ties_wide": "总分平局低于 18%",
        "format": "所有答卷格式通过",
        "exact": "所有原始引文逐字唯一回指",
        "high_evidence": "所有 3–4 分的原始选句独立支撑所报档位",
        "cases_covered": "固定案例能展示 2、3、4 分",
        "cases_supported": "全部展示案例的选句支持所报档位",
    }
    lines.extend(
        [
            "",
            "## 逐条验收",
            "",
            "| 检查 | 结果 |",
            "|---|---|",
            *[
                f"| {v} | {'达到' if gates[k] else '未达到'} |"
                for k, v in criteria.items()
            ],
            "",
            "宽口径采用低于 18%，另报低于 15% 的严格线。语义复核有分歧时，保留第一次评分原样计入分布和平局，不降分重算、不补句、不调权。",
            "",
            "## 按登记顺序抽出的四篇",
            "",
            "先按 2、3、4 分各取一篇，优先选④。再补一篇尚未入选的高分证据缺口。如仍有空位，按原顺序补齐。下方逐字列出读者该项的全组选句，保留其原始保留意见和独立核查结论。",
        ]
    )
    for c in s["cases"]:
        p = papers[c["index"] - 1]
        d = c["dimension"]
        item = p["items"][d]
        lines.extend(
            [
                "",
                f"### 第 {p['index']:02d} 篇 · {LABEL[d]} · 原评 {item['level']} 分",
                "",
                p["claim"],
                "",
                f"**读者先写的保留**　{item['reservation']}",
                "",
            ]
        )
        for q in item["quotes"]:
            lines.extend([qblock(q), ""])
        lines.extend(
            [
                f"**给分理由**　{item['reason_zh']}",
                "",
                f"**独立复核 · {VERDICT[item['audit']['verdict']]}**　{item['audit']['reason_zh']}",
                "",
                f"[本篇投稿来源](https://openreview.net/forum?id={p['id']})",
            ]
        )
    lines.extend(
        [
            "",
            "## 全部 30 篇",
            "",
            "以下按预登记顺序排列。‘分项’依次为①②③④。缺测行保留读者填写的数字和引文偏移，这些数字不进入任何分数统计。",
            "",
            "| 序号 | 论文 ID | 分项 | 有效总分 | 独立复核有保留的项 / 缺测原因 |",
            "|---:|---|---|---:|---|",
        ]
    )
    for p in papers:
        grades = " / ".join(str(p["items"][d]["level"]) for d in DIMS)
        failures = "、".join(
            LABEL[d][0]
            for d in DIMS
            if p["valid"] and p["items"][d]["audit"]["verdict"] != "supported"
        )
        lines.append(
            f"| {p['index']} | {p['id']} | {grades} | {p['total'] if p['valid'] else '缺测'} | {failures or ('全部支持' if p['valid'] else '、'.join(EXCLUDED[k] for k in p['exclusions']))} |"
        )
    lines.extend(
        [
            "",
            "[完整细则](rubric.md) · [逐篇分数、全部引文、位置与复核理由](papers.jsonl.gz) · [精确计数](results.json) · [复现步骤](reproduce.md)",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    papers, packets = paper_results()
    stats = summary(papers, packets)
    jsonl(OUT / "papers.jsonl.gz", papers)
    dump(OUT / "results.json", stats)
    write_bytes(OUT / "report.md", report(papers, stats).encode())
    print(
        "valid",
        stats["valid"],
        "ties",
        stats["tied_pairs"],
        "/",
        stats["all_pairs"],
        "high evidence",
        stats["supported_high"],
        "/",
        stats["high_items"],
    )


if __name__ == "__main__":
    main()
