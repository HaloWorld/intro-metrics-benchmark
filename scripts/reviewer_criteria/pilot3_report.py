"""Recompute half-unit ties, coverage and both preregistered decisions from raw calls."""

from collections import Counter
from itertools import combinations
import json

from files import dump, jsonl, write_bytes
from pilot2 import check_verdicts
from pilot2_report import LABEL, VERDICT, pct
from pilot3 import (
    DIMS,
    LEVELS,
    OUT,
    PREVIOUS,
    assess,
    assess_scope,
    inputs,
    packets_for,
    records,
)

SCOPE = {
    "covered": "范围完整",
    "omitted": "漏选范围原句",
    "unclear": "范围未能判定",
    "unverified": "遗漏引文未核实",
}
FAIL = {
    "recognized": "认出论文",
    "unusable": "标记不可用",
    "format": "格式缺项",
    "quote": "选句未能唯一回指",
}


def qblock(quote):
    return "\n".join("> " + line if line else ">" for line in quote.split("\n"))


def number(value):
    return f"{value:g}"


def read_complete(stage, packets):
    saved = records(stage, packets)
    if len(saved) != len(packets):
        raise ValueError("incomplete registered stage: " + stage)
    return saved


def joined_papers():
    rows = inputs()
    reads = read_complete("score", rows)
    verdicts, coverage = {}, {}
    for stage in ("evidence", "scope"):
        packets = packets_for(stage, rows, reads)
        results = read_complete(stage, packets)
        for packet in packets:
            ans = results[packet["blind_id"]]["response"]
            check_verdicts(packet, ans)
            for key, supplied, check in zip(
                packet["members"], packet["items"], ans["checks"], strict=True
            ):
                if stage == "evidence":
                    verdicts[key, packet["dimension"]] = {
                        k: check[k] for k in ("verdict", "reason_zh")
                    }
                else:
                    scope = assess_scope(supplied, check)
                    if scope["effective_verdict"] == "unverified":
                        # Locate separately returned lines for inspection without changing the judgment.
                        text = supplied["introduction"]
                        fragments = [
                            q for q in check["missing_quote"].splitlines() if q.strip()
                        ]
                        scope["fragment_spans"] = [
                            [text.index(q), text.index(q) + len(q)]
                            if text.count(q) == 1
                            else None
                            for q in fragments
                        ]
                    coverage[key] = scope
    papers = []
    for i, r in enumerate(rows, 1):
        k = r["blind_id"]
        ans = reads[k]["response"]
        checks = assess(r, ans)
        issues = [
            s
            for s, bad in (
                ("recognized", ans["recognized"]),
                ("unusable", ans["unusable"]),
                ("format", not checks["format_ok"]),
                ("quote", not checks["quote_ok"]),
            )
            if bad
        ]
        items = {}
        for d in DIMS:
            item = ans["judgments"][d]
            verdict = verdicts.get((k, d))
            if (verdict is not None) != checks["valid"] or (k in coverage) != checks[
                "valid"
            ]:
                raise ValueError("wrong semantic audit membership")
            combined = (
                None
                if not verdict
                else (
                    verdict["verdict"] == "supported"
                    and (
                        d != "support" or coverage[k]["effective_verdict"] == "covered"
                    )
                )
            )
            items[d] = dict(
                reservation_zh=ans["reservations_zh"][d],
                **item,
                half_note_ok=checks["half_note_ok"][d],
                spans=checks["spans"][d],
                quote_verdict=verdict,
                joint_supported=combined,
            )
            for q, span in zip(item["quotes"], checks["spans"][d], strict=True):
                if span is not None and r["body"][span[0] : span[1]] != q:
                    raise ValueError("quote did not round trip")
        units = [int(2 * items[d]["level"]) for d in DIMS]
        papers.append(
            dict(
                index=i,
                id=r["id"],
                blind_id=k,
                claim_zh=ans["main_claim_zh"],
                reservations_before_marks=list(ans).index("reservations_zh")
                < list(ans).index("judgments"),
                valid=checks["valid"],
                format_ok=checks["format_ok"],
                quote_ok=checks["quote_ok"],
                exclusions=issues,
                exclusion_reason_zh=ans["exclusion_reason_zh"],
                items=items,
                support_roles=ans["support_roles"],
                role_indices_ok=checks["role_indices_ok"],
                scope_audit=coverage.get(k),
                units=units if checks["valid"] else None,
                total=sum(units) / 2 if checks["valid"] else None,
            )
        )
    return papers


def select_cases(valid):
    selected = []
    used = set()

    def first(options):
        picked = next(((p, d) for p, d in options if p["index"] not in used), None)
        if picked:
            p, d = picked
            selected.append(dict(index=p["index"], dimension=d))
            used.add(p["index"])
        return bool(picked)

    first((p, "advance") for p in valid if p["units"][0] % 2)
    first(
        (p, d)
        for grade in (3.5, 4)
        for p in valid
        for d in DIMS
        if p["items"][d]["level"] == grade
    )
    if not first(
        (p, "support") for p in valid if not p["items"]["support"]["joint_supported"]
    ):
        if not first((p, "support") for p in valid if p["units"][2] % 2):
            first((p, "support") for p in valid)
    return selected


def missing_tie_bounds(hist, missing):
    # A new paper placed in a bin of size k creates exactly k new tied pairs.
    bins = [hist[u] for u in range(33)]
    observed = sum(k * (k - 1) // 2 for k in bins)
    high = observed + missing * max(bins) + missing * (missing - 1) // 2
    low = observed
    for _ in range(missing):
        k = min(bins)
        low += k
        bins[bins.index(k)] += 1
    total = sum(bins)
    return dict(
        missing=missing,
        minimum_tied=low,
        maximum_tied=high,
        all_pairs=total * (total - 1) // 2,
    )


def summary(papers):
    valid = [p for p in papers if p["valid"]]
    n = len(valid)
    hist = Counter(sum(p["units"]) for p in valid)
    counts = {
        d: [sum(p["items"][d]["level"] == g for p in valid) for g in LEVELS]
        for d in DIMS
    }
    ties = Counter()
    for a, b in combinations(valid, 2):
        x, y = a["units"], b["units"]
        before = sum(v // 2 for v in x) == sum(v // 2 for v in y)
        after = sum(x) == sum(y)
        ties["all"] += 1
        ties["floor_tied"] += before
        ties["raw_tied"] += after
        ties["separated"] += before and not after
        ties["created"] += after and not before
        ties["identical_components"] += x == y
        ties["compensating_components"] += after and x != y
    if (
        ties["raw_tied"] != sum(c * (c - 1) // 2 for c in hist.values())
        or ties["raw_tied"] != ties["floor_tied"] - ties["separated"] + ties["created"]
    ):
        raise ValueError("half-unit pair counts disagree")
    items = [x for p in valid for x in p["items"].values()]
    semantic = {}
    for name, group in [
        ("all", items),
        ("high", [x for x in items if x["level"] >= 3]),
        ("half", [x for x in items if (2 * x["level"]) % 2]),
        ("upper_half", [x for x in items if x["level"] == 3.5]),
        *[(d, [p["items"][d] for p in valid]) for d in DIMS],
    ]:
        semantic[name] = dict(
            n=len(group),
            quote_only=sum(x["quote_verdict"]["verdict"] == "supported" for x in group),
            combined=sum(x["joint_supported"] for x in group),
        )
    allq = [span for p in papers for x in p["items"].values() for span in x["spans"]]
    unresolved = [
        p["items"]["support"]
        for p in valid
        if p["scope_audit"]["effective_verdict"] == "unverified"
        and p["items"]["support"]["quote_verdict"]["verdict"] == "supported"
    ]
    total, high = semantic["all"], semantic["high"]
    common = dict(
        advance_mode=n > 0 and 2 * max(counts["advance"]) <= n,
        top=n > 0 and all(row[-1] * 10 <= n * 3 for row in counts.values()),
        ties=bool(ties["all"]) and ties["raw_tied"] * 100 < ties["all"] * 15,
        exact=bool(allq) and all(s is not None for s in allq),
    )

    def verdict(field):
        overall = total["n"] > 0 and 100 * total[field] >= 95 * total["n"]
        wide = high["n"] > 0 and 100 * high[field] >= 95 * high["n"]
        strict = high["n"] > 0 and high[field] == high["n"]
        return {
            "overall_95": overall,
            "high_95": wide,
            "high_all": strict,
            "overall_wide_decision": all(common.values()) and overall and wide,
            "overall_strict_decision": all(common.values()) and overall and strict,
        }

    return dict(
        attempted=len(papers),
        valid=n,
        exclusions=dict(Counter(s for p in papers for s in p["exclusions"])),
        format_pass=sum(p["format_ok"] for p in papers),
        papers_all_quotes=sum(p["quote_ok"] for p in papers),
        matched=sum(s is not None for s in allq),
        quotes=len(allq),
        half_notes_valid=sum(x["half_note_ok"] for x in items if (x["level"] * 2) % 2),
        levels=list(LEVELS),
        level_counts=counts,
        hist={number(u / 2): hist[u] for u in sorted(hist)},
        missing_sensitivity=missing_tie_bounds(hist, len(papers) - n),
        ties={
            k: ties[k]
            for k in (
                "all",
                "raw_tied",
                "identical_components",
                "compensating_components",
                "floor_tied",
                "separated",
                "created",
            )
        },
        scope=dict(Counter(p["scope_audit"]["effective_verdict"] for p in valid)),
        semantic=semantic,
        unverified_only={
            "all": len(unresolved),
            "high": sum(x["level"] >= 3 for x in unresolved),
        },
        common=common,
        evidence_gates={k: verdict(k) for k in ("quote_only", "combined")},
        cases=select_cases(valid),
    )


def support_cell(group, method):
    return f"{group[method]}/{group['n']}（{pct(group[method], group['n'])}）"


def report(papers, s):
    n, ties = s["valid"], s["ties"]
    missing = s["missing_sensitivity"]
    combined = s["evidence_gates"]["combined"]
    result = (
        "宽、严两条线都达到"
        if combined["overall_strict_decision"]
        else (
            "达到宽线，严线有未通过项"
            if combined["overall_wide_decision"]
            else "宽、严两条验收线均未达到"
        )
    )
    old = json.loads((PREVIOUS[1] / "results.json").read_bytes())
    lines = [
        "# 半分量表 · 最后一次历史体检",
        "",
        f"**{result}。** 24 篇新历史稿中 {n} 篇有效，{ties['raw_tied']}/{ties['all']} 对同分（{pct(ties['raw_tied'], ties['all'])}）。是否正式冻结由发起人决定。",
        "",
        "预登记提交为 `c3b7033`。同一份量表、同一套等权总分用于全部论文，评分只读匿名引言。ICLR 2023 三个历史展示档各 8 篇，前两批及候补已排除。各档等量抽取，比例只描述本批。",
        "",
        "## 三处修订",
        "",
        "①的常规组件替换、局部提速或涨点止于 2 分。到 3 分要有原句交代前作硬前提或实质障碍，以及本文在可比条件下实际如何跨过它。每项都可给半分，须写一句说明已超出下档的事实和离上档所差的一环。③把核心主张的量词、适用条件或宽泛承诺与结果一并圈出。②④的全部整数档定义与上轮逐字一致。",
        "",
        "## 各项分布",
        "",
        "| 项目 | " + " | ".join(map(number, LEVELS)) + " | 4 分率 |",
        "|---|" + "---:|" * 10,
    ]
    for d in DIMS:
        counts = s["level_counts"][d]
        top_share = f"{counts[-1]}/{n}（{100 * counts[-1] / n:g}%）" if n else "无分母"
        lines.append("| " + " | ".join([LABEL[d], *map(str, counts), top_share]) + " |")
    adv = s["level_counts"]["advance"]
    modes = "、".join(number(g) for g, c in zip(LEVELS, adv) if c == max(adv))
    lines.extend(
        [
            "",
            f"①最多的是 {modes} 分，占 {max(adv)}/{n}（{pct(max(adv), n)}）。上批为 23/28 篇给 3 分。全体 {4 * n} 个有效分项中，{s['semantic']['half']['n']} 个使用半分，{s['semantic']['upper_half']['n']} 个得 3.5 分，{sum(row[-1] for row in s['level_counts'].values())} 个得 4 分。",
            "",
            "## 总分与平局",
            "",
            "| 总分 | " + " | ".join(s["hist"]) + " |",
            "|---|" + "---:|" * len(s["hist"]),
            "| 篇数 | " + " | ".join(map(str, s["hist"].values())) + " |",
            "",
            f"正式判读用原始半分和。本批 {ties['raw_tied']}/{ties['all']} 对同分，{ties['identical_components']} 对四项全同，{ties['compensating_components']} 对由不同分项相加打平。上批为 {old['tied_pairs']}/{old['all_pairs']}（{pct(old['tied_pairs'], old['all_pairs'])}），两批论文不同。",
            "",
            f"对同一批原答，只取每项已完全满足的下方整数档时，有 {ties['floor_tied']}/{ties['all']} 对同分（{pct(ties['floor_tied'], ties['all'])}）。恢复原半分后，拆开了其中 {ties['separated']} 对，同时新增 {ties['created']} 对平局。这是对半分分辨力的检查，没有重新评分或选取其他总分。",
            "",
            f"补充说明缺测的影响。若将 {missing['missing']} 篇缺测稿也计入全部 {s['attempted']} 篇，允许它们取任何合法总分，本批所有 {missing['all_pairs']} 对的平局率最低为 {pct(missing['minimum_tied'], missing['all_pairs'])}，最高为 {pct(missing['maximum_tied'], missing['all_pairs'])}。这是缺测边界，验收仍用有效稿原读数。",
            "",
            "## 证据与③的范围查漏",
            "",
            f"全部 {s['attempted']} 份答卷中 {s['format_pass']} 份格式通过，{s['matched']}/{s['quotes']} 段原始引文逐字唯一回指。有效稿的 {s['half_notes_valid']}/{s['semantic']['half']['n']} 个半分有单句说明。缺测可有多种原因，分别为"
            + (
                "、".join(f"{FAIL[k]} {v} 篇" for k, v in s["exclusions"].items())
                or "无"
            )
            + "。",
            "",
            "| 核查对象 | 只看原选句 | 计入③范围查漏 |",
            "|---|---:|---:|",
        ]
    )
    for k, label in [
        ("all", "全部"),
        ("high", "高分（≥3）"),
        ("half", "半分"),
        ("upper_half", "3.5 分"),
        *LABEL.items(),
    ]:
        g = s["semantic"][k]
        lines.append(
            "| "
            + " | ".join(
                [
                    label,
                    support_cell(g, "quote_only") if g["n"] else "无此项",
                    support_cell(g, "combined") if g["n"] else "无此项",
                ]
            )
            + " |"
        )
    old_supported = sum(
        c["supported"] for dim in old["audit_by_level"].values() for c in dim.values()
    )
    lines.extend(
        [
            "",
            f"上批仅凭原选句核查，全体为 {old_supported}/{4 * old['valid']}，高分为 {old['supported_high']}/{old['high_items']}。上批没有逐篇回到整段匿名引言查找漏掉的范围词，本表左侧是可比口径。",
        ]
    )
    scope_counts = "、".join(f"{SCOPE[k]} {v} 篇" for k, v in s["scope"].items())
    lines.extend(
        [
            "",
            f"③独立对照引言后，{scope_counts or '没有有效稿'}。计入范围查漏时，③须同时满足选句支持所给档位、选句覆盖核心主张实质范围。其他项沿用引文核查。所有复核均采用同型号的新会话。遗漏原句只用于记录缺口，分数保留首次读数。",
            "",
            "## 两种验收口径",
            "",
            "| 检查 | 结果 |",
            "|---|---|",
        ]
    )
    gates = {**s["common"], **combined}
    for k, label in [
        ("advance_mode", "①单档占比 ≤50%"),
        ("top", "四项各自 4 分占比 ≤30%"),
        ("ties", "总分平局率 <15%"),
        ("exact", "所有引文逐字唯一回指"),
        ("overall_95", "全部分项获支持 ≥95%"),
        ("high_95", "高分项获支持 ≥95%"),
        ("high_all", "高分项全部获支持"),
        ("overall_wide_decision", "宽口径整体"),
        ("overall_strict_decision", "严口径整体"),
    ]:
        lines.append(f"| {label} | {'达到' if gates[k] else '未达到'} |")
    if s["unverified_only"]["all"]:
        all_items, high = s["semantic"]["all"], s["semantic"]["high"]
        optimistic_all = all_items["combined"] + s["unverified_only"]["all"]
        optimistic_high = high["combined"] + s["unverified_only"]["high"]
        lines.extend(
            [
                "",
                f"若暂将核查员自身引文未核实、且原选句已获支持的分项全部算作通过，全体为 {optimistic_all}/{all_items['n']}（{pct(optimistic_all, all_items['n'])}），高分为 {optimistic_high}/{high['n']}（{pct(optimistic_high, high['n'])}）。两条验收线使用上表登记的原读数。",
            ]
        )
    failed = [
        (p, d, x)
        for p in papers
        if p["valid"]
        for d, x in p["items"].items()
        if not x["joint_supported"]
    ]
    if failed:
        lines.extend(
            [
                "",
                f"<details><summary>展开 {len(failed)} 个未获综合支持的分项</summary>",
                "",
            ]
        )
        for p, d, x in failed:
            lines.extend(
                [
                    f"**第 {p['index']:02d} 篇 · {LABEL[d]} · 原评 {number(x['level'])} 分**",
                    "",
                ]
            )
            if x["quote_verdict"]["verdict"] != "supported":
                lines.extend([f"选句复核认为，{x['quote_verdict']['reason_zh']}", ""])
            scope = p["scope_audit"]
            if d == "support" and scope["effective_verdict"] != "covered":
                lines.extend([f"范围查漏认为，{scope['reason_zh']}", ""])
                if scope["missing_quote"]:
                    if scope["effective_verdict"] == "unverified":
                        lines.extend(
                            [
                                "核查员提交的文字无法作为一段连续引文回指。以下保留其原答，各独立行的字符位置为 "
                                + str(scope["fragment_spans"])
                                + "。",
                                "",
                            ]
                        )
                    lines.extend([qblock(scope["missing_quote"]), ""])
        lines.extend(["</details>", ""])
    lines.extend(["", "## 按事前顺序抽出的实例", ""])
    for c in s["cases"]:
        p = papers[c["index"] - 1]
        d = c["dimension"]
        item = p["items"][d]
        lines.extend(
            [
                f"### 第 {p['index']:02d} 篇 · {LABEL[d]} · {number(item['level'])} 分",
                "",
                p["claim_zh"],
                "",
                f"**顶格保留**　{item['reservation_zh']}",
                "",
            ]
        )
        if item["half_step_zh"]:
            lines.extend([f"**半分的一句话**　{item['half_step_zh']}", ""])
        for q in item["quotes"]:
            lines.extend([qblock(q), ""])
        check = item["quote_verdict"]
        lines.extend(
            [f"**选句复核 · {VERDICT[check['verdict']]}**　{check['reason_zh']}", ""]
        )
        if d == "support":
            scope = p["scope_audit"]
            lines.extend(
                [
                    f"**范围查漏 · {SCOPE[scope['effective_verdict']]}**　{scope['reason_zh']}",
                    "",
                ]
            )
            if scope["missing_quote"]:
                lines.extend(
                    [
                        "复核指出的遗漏原文，仅供核查。",
                        "",
                        qblock(scope["missing_quote"]),
                        "",
                    ]
                )
        lines.extend([f"[历史投稿来源](https://openreview.net/forum?id={p['id']})", ""])
    lines.extend(
        [
            "## 全部逐篇结果",
            "",
            "| 序号 | 论文 ID | ① / ② / ③ / ④ | 总分 | ③范围查漏 | 有保留的证据或缺测原因 |",
            "|---:|---|---|---:|---|---|",
        ]
    )
    for p in papers:
        grades = " / ".join(number(p["items"][d]["level"]) for d in DIMS)
        issues = "、".join(
            LABEL[d][0]
            for d in DIMS
            if p["valid"] and not p["items"][d]["joint_supported"]
        )
        missing = "、".join(FAIL[k] for k in p["exclusions"])
        scope = SCOPE[p["scope_audit"]["effective_verdict"]] if p["valid"] else "—"
        lines.append(
            f"| {p['index']} | {p['id']} | {grades} | {number(p['total']) if p['valid'] else '缺测'} | {scope} | {issues or missing or '全部支持'} |"
        )
    lines.extend(
        [
            "",
            "[量表](rubric.md) · [预登记](protocol.md) · [全部原句、半分理由与复核](papers.jsonl.gz) · [精确计数](results.json) · [离线复算](reproduce.md)",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    papers = joined_papers()
    value = summary(papers)
    jsonl(OUT / "papers.jsonl.gz", papers)
    dump(OUT / "results.json", value)
    write_bytes(OUT / "report.md", report(papers, value).encode())
    print(
        "valid",
        value["valid"],
        "ties",
        value["ties"],
        "combined evidence",
        value["semantic"]["all"],
        value["semantic"]["high"],
    )


if __name__ == "__main__":
    main()
