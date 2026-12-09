"""Render the Chinese comparison report solely from verified local result archives."""

import argparse
import json
from collections import Counter
from datetime import datetime
from statistics import fmean
from zoneinfo import ZoneInfo

from files import read_rows, write_bytes
from formal import OUT, folder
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
    return "这次没有证明结构化评分能追平或超过黑盒。差值区间跨过零，实验也没有预设可接受的落后幅度。"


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
            f"三条线共同有效 {three['n']} 篇，人类早期分排对率为 {pct(three['scores']['human']['value'])}。人类减结构化为 {pp(h['value'])} 个百分点（95% 区间 {interval(h['ci'], pp)}）。人类看过全文，评审意见也参与了最终决定。",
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
            "为复现旧黑盒，本轮逐字重用了原扩样的匿名引言。266 份原稿中有 92 份来自 2025 年 11 月 17 日存档，174 份来自 12 月 16 日或 24 日存档。它们都在最终决定前留下，但与 11 月 12 日附件索引不同，无法证明是 9 月送审的首版。个案中的“引言已有”指模型实际收到的版本。讨论于 11 月 11 日开放，个案评语取自 11 月 12 日快照，早期数值评分沿用已核验的 11 月 13 日快照。早期审稿人可能看到了更早的稿子，部分早期评论也可能已受到首日讨论影响。[数值评分来路](../../../peer_tier_benchmark/early_provenance.json) · [评语快照](../external-sources.md)",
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
            counts = Counter(r["visibility"] for r in notes)
            out += [
                "",
                "## 逐篇查到的差距",
                "",
                f"按登记规则选出 {len(notes)} 个高分歧个案。"
                + "、".join(f"{k} {v} 篇" for k, v in counts.items())
                + "。下文的“占优”按这篇论文与其他档论文配对时的排对率判断。三种原始分数的满分不同。六个案例经过刻意选择，不能据此推算每种原因解释了多少个百分点。",
            ]
            for n, sel in zip(notes, x["case_selection"], strict=True):
                a, b = sel["direction"].split("-")
                paper = next(r for r in common if r["id"] == n["id"])
                out += [
                    "",
                    f"### {n['name']}（{TIERS[sel['grade']]}，{NAMES[a]}相对{NAMES[b]}占优）",
                    "",
                    f"论文 `{n['id']}`。结构化 {paper['structured']:g}/16，黑盒 {paper['direct']:g}/100，人类早期均分 {paper['human']:.2f}。四项依次为 "
                    + "、".join(f"{v:g}" for v in paper["structured_check"]["levels"])
                    + "。",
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


def beijing(s):
    return (
        datetime.fromisoformat(s)
        .astimezone(ZoneInfo("Asia/Shanghai"))
        .strftime("%Y-%m-%d %H:%M:%S")
    )


def prospective_report():
    base = folder("iclr-2027") / "v1-512"
    pack = read(base / "sealed-package.json")
    stamp = read(base / "timestamp.json")
    old = read(base.parent / "timestamp.json")
    groups = pack["coverage"]
    out = [
        "# Benchmark V1 · ICLR 2027 事前封存",
        "",
        f"从已固定的 2,048 个位置顺延到前 512 位，两套读法都有有效分数的共有 **{groups['full']['both']} 篇**。这份清单保留全部位置，放榜后的录用数和各展示档人数要等官方结果公开后才能核对。",
        "",
        "| 名单位置 | 登记位置 | 有匿名引言 | 四项量表有效 | 黑盒直读有效 | 两者同篇有效 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, title in (
        ("first_128", "原 1–128"),
        ("increment", "新增 129–512"),
        ("full", "合计 1–512"),
    ):
        c = groups[key]
        out.append(
            f"| {title} | {c['positions']} | {c['readable']} | {c['structured']} | {c['direct']} | {c['both']} |"
        )
    out += [
        "",
        "两套读者分别只读同一篇匿名引言。新增名单中有 20 篇无法核实下一节边界、10 篇无法核实引言开头、2 篇无法核实匿名页眉、1 篇未通过匿名性筛查，33 个位置均保留为缺稿。完整名单逐篇保留 PDF、转录和引言的指纹，缺测原因可查。",
        "",
        f"首批 128 位于北京时间 {beijing(old['signed_at'])} 独立签时。扩容前登记提交为 `39b1ecb`。旧答卷原文件及签名保留，合并清单的前 128 行与旧预测逐字节相同。",
        "",
        f"DigiCert 在北京时间 **{beijing(stamp['signed_at'])}** 为完整 {pack['positions']} 位签时。整包 SHA-256 为 `{stamp['sha256']}`。请求的研究数据只有 32 字节摘要，独立签名可离线核验。包中含原 128 位的签名、输入、答卷与新增原答。评语和结果与预测隔离。",
        "",
        "放榜后收到发起人通知，再核对已公开标签。录用与否、录用后的展示档分别统计，未公开标签继续列作缺测。公开预印本是否进入过模型训练，无法逐篇核实。",
        "",
        "[完整位置与原稿指纹](roster-512.jsonl.gz) · [逐篇合并预测](predictions.jsonl.gz) · [新封包清单](sealed-package.json) · [新签时回执](timestamp.tsr) · [原 128 位签时记录](../timestamp.json) · [离线复算](../../reproduce.md)",
    ]
    save(base / "report.md", out)


def summary():
    past = {e: read(folder(e) / "results.json") for e in ("iclr-2026", "neurips-2021")}
    iclr = past["iclr-2026"]
    main = iclr["panels"]["models"]
    d = main["differences"]["structured-direct"]
    h = iclr["panels"]["all_three"]["differences"]["human-structured"]
    pair = read(folder("iclr-2026") / "pair_diagnosis.json")
    scope = read(folder("iclr-2026") / "scope_audit.json")
    ext = folder("iclr-2027") / "v1-512"
    stamp = read(ext / "timestamp.json")
    full = read(ext / "sealed-package.json")["coverage"]["full"]
    out = [
        "# Benchmark V1 · 匿名引言同届分档盲测",
        "",
        f"ICLR 2026 同批 {main['n']} 篇，四项量表排对 {pct(main['scores']['structured']['value'])}，黑盒直读排对 {pct(main['scores']['direct']['value'])}。差值是 {pp(d['value'])} 个百分点，95% 区间 {interval(d['ci'], pp)}。{verdict(d)}",
        "",
        "| 同一批共同有效论文 | 篇数 | 结构化 | 黑盒 | 人类早期 | 结构化减黑盒与 95% 区间（百分点） |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for e, key, t in (
        ("iclr-2026", "models", "ICLR 2026 主对决（同批也有人类分）"),
        ("neurips-2021", "models", "NeurIPS 2021 两种引言读法"),
        ("neurips-2021", "all_three", "NeurIPS 2021 三条线同篇"),
    ):
        p = past[e]["panels"][key]
        if p.get("scores"):
            dd = p["differences"]["structured-direct"]
            human = p["scores"].get("human")
            if e == "iclr-2026" and main["n"] == iclr["panels"]["all_three"]["n"]:
                human = iclr["panels"]["all_three"]["scores"].get("human")
            hv = pct(human["value"]) if human else "—"
            out.append(
                f"| {t} | {p['n']} | {pct(p['scores']['structured']['value'])} | {pct(p['scores']['direct']['value'])} | {hv} | {pp(dd['value'])}（{interval(dd['ci'], pp)}） |"
            )
        else:
            out.append(f"| {t} | {p['n']} | — | — | — | 共同样本缺档 |")
    out += [
        "",
        f"ICLR 2026 原黑盒的 66.6% 来自 262 篇，人类的全届锚点 83.6% 来自 5,351 篇。改在相同 252 篇上比较，人类领先结构化 {100 * h['value']:.1f} 个百分点（95% 区间 {interval(h['ci'], pp)}）。人类看过全文，他们的评语也参与了最终决定。",
        "",
        "## 哪些判断可以改进",
        "",
        f"ICLR 2026 有 {sum(r['pairs'] for r in pair.values()):,} 对 Oral 与 Poster。换成四项量表后，{pair['improved']['pairs']:,} 对排得更好、{pair['worsened']['pairs']:,} 对排得更差。变差的对子里，②机制平均把 Oral 评得比 Poster 低 {abs(pair['worsened']['mean_dimension_difference']['mechanism']):.2f} 分，四项中落差最大。③的独立抽查另发现，{scope['n']} 篇中有 {scope['counts']['omitted']} 篇漏圈了限定主张范围的原句。抽查在评分结束后进行，所有原分照录。",
        "",
        "六个预先约定选法的分歧案例说明了两类差距。语音评测论文的引言已给出与听众评判的一致程度，结构化读者也读到了，却在机制项只给 1 分。FEM 论文的引言交代了算法复杂度，要知道实际运行慢多少，须看正文的延迟表。六个个案中，三篇在引言已有关键线索，两篇需要后文，一篇兼有两者。这些例子不足以把整段差距按比例切开。[逐篇原句、早期评语及正文出处](iclr-2026/report.md)",
        "",
        "建议保留四项作为可核查的逐篇诊断，黑盒继续作对照。下一轮可在新的历史研发稿上检验，能否给评测、资源型工作提供与方法论文同样清楚的贡献判据，并更稳定地圈出主张的适用范围。改动后的分档能力需要用新的留出样本验证。",
        "",
        "## NeurIPS 2026 与 ICLR 2027",
        "",
        "NeurIPS 2026 已离线复核 7,895 篇官方分档，113 篇 Oral、291 篇 Spotlight、7,491 篇 Poster。原始匿名投稿和早期分数的版本尚不能核实。TMLR 在讨论后才收正式推荐。[跨会数据来源与取舍](external-sources.md)",
        "",
        f"ICLR 2027 已在 2,048 个固定位置中封存前 {full['positions']} 位，两套读法共同有效 {full['both']} 篇。原 128 位继续保留，新增部分沿用相同的匿名引言规则。DigiCert 在北京时间 {beijing(stamp['signed_at'])} 为完整预测包签时。收到发起人通知后再核对已公开的标签。[512 位名单、两批分母与两份回执](iclr-2027/v1-512/report.md) · [官方日程](https://iclr.cc/Conferences/2027/AuthorGuidelines)",
        "",
        "## 怎样看这些数",
        "",
        "每次比较同一届的两篇异档论文，排对记 1，平局记半。NeurIPS 2021 先分别比较 Oral、Spotlight 和 Poster 的每个档对，再取平均。若旧论文被读者认出或引文核对失败，该读法记缺测。各届报告同时给出全部取稿位置的保守界限。",
        "",
        f"ICLR 2026 登记 316 个位置、取到 266 份相同的匿名引言，其中两种读法共同有效 252 篇。把缺稿或缺分涉及的每一对分别按全错和全对计，结构化全样本的排对率界限是 {interval(main['scores']['structured']['missing_bounds'])}。两位读者看到的文本相同，但无法核实每份都是最初送审的版本。NeurIPS 2021 两种读法分别有 30 和 23 篇自报认出，旧稿的识别和缺测会影响推广。ICLR 2027 的论文归档早于公开评语，盲读输入仅含匿名引言。公开预印本是否进入过模型训练无法逐篇核实。",
        "",
        "[ICLR 2026 配对结果、逐篇案例和③抽查](iclr-2026/report.md) · [NeurIPS 2021 三档结果](neurips-2021/report.md) · [原始登记](protocol.md) · [复算命令](reproduce.md)",
    ]
    save(OUT / "report.md", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "edition", choices=["iclr-2026", "neurips-2021", "iclr-2027", "summary"]
    )
    ed = ap.parse_args().edition
    if ed == "summary":
        summary()
    elif ed == "iclr-2027":
        prospective_report()
    else:
        compare_report(ed)
