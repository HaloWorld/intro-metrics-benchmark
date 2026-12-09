"""Render the same validated three sections as Markdown and self-contained HTML."""

import html
import json
import re
from collections import Counter
from pathlib import Path

from scripts.reviewer_criteria.files import write_bytes

from .model import AXES, INTRO, LEVELS, validate
from .references import read_profiles, rubric_cells, standing

CHECK_LABEL = {
    "screened": "已对输入文字做规则筛查",
    "archive_verified": "已核对归档门禁与来源",
    "blocked": "未通过",
    "not_requested": "本次未检查",
}
STAGE = {"v1": "编号 V1", "claims": "V3 引言立靶", "risks": "V3 正文四项"}
ORIGIN = {
    "archive": "历史回执",
    "batch": "本次提交",
    "cache": "本地缓存",
    "resumed": "续接已有请求",
    "not_submitted": "未提交评分请求",
    "unconfirmed_submission": "首次提交时间待核",
}


def public_reason(reason):
    if reason.startswith(("OpenAI ", "Batch ")):
        return "读稿服务未完成这次请求，详情见技术审计。"
    return (
        reason.replace("编号 V1 原量表", "引言评分标准")
        .replace("编号 V1", "引言")
        .replace("引言立靶", "引言承诺")
        .replace("正文四项", "正文核查")
        .replace("V3", "正文核查")
    )


def content(r):
    a, b, q = r["intro"], r["body"], r["quality"]
    sections = [
        ("intro", "引言四项改稿建议", []),
        ("body", "正文风险自查清单", []),
        ("quality", "技术审计与回执", []),
    ]
    rows = sections[0][2]
    if a["status"] == "ready":
        rows.extend(
            [
                ("h", f"引言排序分　{a['total']:g} / 16"),
                ("p", "四项原分等权相加。"),
                ("p", "核心主张　" + a["claim"]),
            ]
        )
        for num, (dim, name) in enumerate(INTRO.items(), 1):
            v = a["items"][dim]
            rows.extend(
                [
                    ("h", f"{num}. {name}　{v['score']:g} / 4"),
                    ("p", "保留意见　" + v["reservation"]),
                    ("p", "改写建议　" + v["revision"]),
                ]
            )
            if dim == "mechanism" and a["mechanism_tip"]:
                rows.append(("p", "②项参考　" + a["mechanism_tip"]))
            rows.append(("refs", v["citations"]))
    else:
        rows.append(("p", "引言分暂缺。" + public_reason(a["reason"])))
    rows = sections[1][2]
    if b["status"] == "ready":
        rows.append(
            (
                "p",
                "以下问题供作者和编辑回查原稿。高风险项列出需要验证的条件，排序分只取自引言。",
            )
        )
        for c in b["targets"]:
            rows.extend([("p", "引言承诺　" + c["claim"]), ("refs", [c["citation"]])])
        for axis, name in AXES.items():
            rows.append(("h", name))
            for v in b["items"][axis]:
                rows.extend(
                    [
                        ("level", LEVELS[v["level"]]),
                        ("p", v["question"]),
                        ("p", "核查动作　" + v["action"]),
                        ("refs", v["citations"]),
                    ]
                )
    else:
        rows.append(("p", public_reason(b["reason"])))
    rows = sections[2][2]
    for part, label in (("introduction", "引言"), ("body", "正文")):
        c = q[part]
        rows.append(
            (
                "p",
                f"{label}匿名检查　{CHECK_LABEL[c['anonymity']]}。完整度　{CHECK_LABEL[c['completeness']]}。",
            )
        )
        for s in c["notes"]:
            rows.append(("p", s))
    for module in (a, b):
        if module["status"] == "withheld":
            rows.append(("p", "缺测原由　" + module["reason"]))
    cs = q["citations"]
    rows.append(
        (
            "p",
            f"唯一回指　{cs['text_verified']} 次文字引用通过，{cs['figure_verified']} 次图像引用按图块及文件指纹通过，{cs['failed']} 次未通过。多项共用一处时分别计次。",
        )
    )
    rows.extend(("p", s) for s in cs["issues"])
    cost = q["billing"]
    fee = "金额待核" if cost["new_usd"] is None else "$" + cost["new_usd"]
    rows.append(
        (
            "p",
            f"本次新增　输入 {cost['new_input_tokens']} tokens，输出 {cost['new_output_tokens']} tokens，费用 {fee}。",
        )
    )
    for c in cost["receipts"]:
        u = c["usage"]
        detail = (
            f"输入 {u['input_tokens']}（含缓存读 {u['cached_input_tokens']}、写 {u['cache_write_tokens']}），输出 {u['output_tokens']} tokens，用量折合 \x24{c['usd']}"
            if u
            else "用量回执待核"
        )
        rows.append(
            (
                "p",
                f"{STAGE[c['stage']]} · {ORIGIN[c['origin']]} · {c['model']} Batch / medium　{detail}。",
            )
        )
    return sections


def md_safe(s):
    s = html.escape(s, quote=False)
    return re.sub(r"([\\\[\]()*_~\x60#!|])", r"\\\1", s).replace("\n", " ")


def where(c):
    return (
        f"{c['block']} · 字符 {c['start']}–{c['end']}"
        if c["kind"] == "text"
        else f"{c['block']} · 原图 {c['source_sha256'][:12]}"
    )


def markdown(r):
    validate(r)
    out = ["# 作者改稿报告", "", f"稿件 {r['source_id']}", ""]
    for section, title, rows in content(r):
        if section == "body" and r["body"]["status"] == "not_requested":
            continue
        if section == "quality":
            out.extend(["<details><summary>技术审计与回执</summary>", ""])
        else:
            out.extend(["## " + title, ""])
        for kind, v in rows:
            if kind == "refs":
                for c in v:
                    out.extend([f"> **{where(c)}**　{md_safe(c['quote'])}", ""])
            else:
                out.extend(
                    [
                        ("### " if kind == "h" else "")
                        + (
                            ("**" + md_safe(v) + "**")
                            if kind == "level"
                            else md_safe(v)
                        ),
                        "",
                    ]
                )
    out.extend(["</details>", ""])
    return "\n".join(out)


ASSETS = Path(__file__).parent
URGENCY = ("high", "minor", "external", "clear")
SHORT_LEVEL = {
    "high": "高风险",
    "minor": "次要提醒",
    "external": "主文未展开",
    "clear": "未见明显缺口",
}
esc = html.escape


def risk_list(body):
    if body["status"] != "ready":
        return []
    records = [
        (axis, f"risk-{axis}-{i + 1}", f)
        for axis in AXES
        for i, f in enumerate(body["items"][axis])
    ]
    return sorted(records, key=lambda rec: URGENCY.index(rec[2]["level"]))


def citation_cards(citations):
    out = []
    for c in citations:
        label = esc(c["block"])
        detail = (
            f"字符 {c['start']}–{c['end']}"
            if c["kind"] == "text"
            else f"原图 · 文件指纹 {esc(c['source_sha256'][:12])}"
        )
        if c["block"].startswith("A"):
            detail = "归档引言段 · " + detail
        out.append(
            f'<figure class="citation"><figcaption class="citation-head"><span class="block">{label}</span><span>{detail}</span></figcaption>'
            f"<blockquote>{esc(c['quote'])}</blockquote></figure>"
        )
    return "".join(out)


def quote_drawer(citations, *, expanded=False):
    return (
        f'<details class="drawer citations"{" open" if expanded else ""}><summary>查看原文依据'
        f"（{len(citations)} 处）</summary>{citation_cards(citations)}</details>"
    )


def score_drawer(cells, index, score):
    out = [
        '<details class="drawer grading"><summary>本项 0–4 分判定标准</summary><ul class="rubric">'
    ]
    for point, row in enumerate(cells):
        hit = ' class="current" aria-current="true"' if score == point else ""
        out.append(f"<li{hit}><b>{point} 分</b><span>{esc(row[index])}</span></li>")
        if score == point + 0.5:
            out.append(
                f'<li class="current" aria-current="true"><b>{score:g} 分</b>'
                f"<span>已满足 {point} 分条件，且原句有进一步的证据；距 {point + 1} 分还差一个能具体指出的环节。</span></li>"
            )
    out.append(
        '</ul><p class="rubric-note">半分须有超过低一档的原句证据，并指出上档尚缺的一环。</p></details>'
    )
    return "".join(out)


def radar_points(dims):
    return [
        (170 + dx * v, 107 + dy * v)
        for (dx, dy), v in zip(((0, -18), (18, 0), (0, 18), (-18, 0)), dims)
    ]


def points(dims):
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in radar_points(dims))


def swatch(color, dash=""):
    return f'<svg class="swatch" viewBox="0 0 24 10" aria-hidden="true"><path d="M1 5H23" stroke="{color}" stroke-width="2.7" stroke-dasharray="{dash or "none"}"/></svg>'


def radar(items, profiles):
    values = [items[d]["score"] for d in INTRO]
    out = [
        '<svg class="radar" viewBox="0 0 340 210" role="img" aria-labelledby="radar-title radar-desc">',
        '<title id="radar-title">引言四项得分与所选实测均值</title>',
        '<desc id="radar-desc">各轴从中心的 0 分到外圈的 4 分，从上顺时针依次为前作推进、作用机制、证据匹配、问题分量。各参考线的四维均值列在图下。</desc>',
    ]
    for n in range(1, 5):
        out.append(
            f'<polygon points="{points([n] * 4)}" fill="none" stroke="#d6e0e0"/>'
        )
    out.append('<path d="M170 35V179 M98 107H242" fill="none" stroke="#d6e0e0"/>')
    for txt, x, y in (
        ("前作推进", 170, 19),
        ("作用机制", 276, 111),
        ("证据匹配", 170, 201),
        ("问题分量", 64, 111),
    ):
        out.append(
            f'<text class="axis-label" x="{x}" y="{y}" text-anchor="middle" font-size="13">{txt}</text>'
        )
    out.append(
        '<text x="175" y="103" font-size="10">0</text><text x="175" y="39" font-size="10">4</text>'
    )
    for p in profiles:
        hidden = "" if p["default_on"] else " hidden"
        out.append(
            f'<g id="line-{esc(p["id"])}" class="ref-layer"{hidden}><title>{esc(p["label"])}</title>'
            f'<polygon points="{points(p["dims"])}" fill="none" stroke="{p["color"]}" stroke-width="2.25" stroke-dasharray="{p["dash"] or "none"}"/></g>'
        )
    out.append(
        f'<polygon points="{points(values)}" fill="#0d5c63" fill-opacity=".12" stroke="#0d5c63" stroke-width="3"/>'
    )
    out.extend(
        f'<circle cx="{x:g}" cy="{y:g}" r="3.3" fill="white" stroke="#0d5c63" stroke-width="2"/>'
        for x, y in radar_points(values)
    )
    return "".join(out) + "</svg>"


def switches(profiles):
    out = [
        '<div class="profile-controls"><fieldset><legend class="sr">雷达图参考线，多选</legend><div class="switches">',
        '<span class="self-key">' + swatch("#0d5c63") + "本稿</span>",
    ]
    for p in profiles:
        checked = " checked" if p["default_on"] else ""
        out.append(
            f'<label class="switch"><input type="checkbox" data-profile="{p["id"]}" aria-controls="line-{p["id"]} note-{p["id"]}"{checked}>'
            f"{swatch(p['color'], p['dash'])}{esc(p['label'])}</label>"
        )
    out.append(
        '</div></fieldset><ul class="source-notes" aria-live="polite" aria-label="已选参考线的样本及均值">'
    )
    for p in profiles:
        hidden = "" if p["default_on"] else " hidden"
        numbers = " / ".join(f"{x:.2f}" for x in p["dims"])
        out.append(
            f'<li id="note-{p["id"]}"{hidden}><b>{esc(p["label"])}</b> · {p["n"]} 篇 · 顺时针四项 {numbers} · 总分均值 {p["total_mean"]:.2f}。{esc(p["source_note"])}</li>'
        )
    return (
        "".join(out)
        + '</ul><p id="no-comparison" class="muted" hidden>当前仅显示本稿。</p></div>'
    )


def overview(intro, records, profiles, accepted):
    out = ['<section class="hero" aria-label="本稿总览"><div class="hero-grid"><div>']
    if intro["status"] == "ready":
        total = intro["total"]
        lower, ties, n = standing(total, accepted)
        out.append(
            f'<div class="score-head"><span class="score">{total:g} <small>/ 16</small></span><span class="muted">引言总分</span></div>'
            f'<p class="standing">高于 <b>{100 * lower / n:.1f}%</b> 的顶会录用样本（{lower}/{n} 篇，另有 {ties} 篇同分）。</p>'
        )
        out.append(radar(intro["items"], profiles))
    else:
        out.append(
            '<h2>引言评分暂缺</h2><p class="no-data">'
            + esc(public_reason(intro["reason"]))
            + "</p>"
        )
    out.append("</div>")
    if intro["status"] == "ready" or records:
        out.append('<div class="hero-summary">')
        if intro["status"] == "ready":
            out.append(
                '<h2>核心主张</h2><p class="claim">' + esc(intro["claim"]) + "</p>"
            )
        if records:
            counts = Counter(f["level"] for _, _, f in records)
            out.append(
                '<div class="counts" aria-label="正文核查发现数">'
                + "".join(
                    f'<span class="count {k}">{SHORT_LEVEL[k]} {counts[k]}</span>'
                    for k in URGENCY
                    if counts[k]
                )
                + "</div>"
            )
            _, anchor, urgent = records[0]
            if urgent["level"] == "high":
                out.append(
                    f'<a class="priority" href="#{anchor}"><strong>⚡ 优先核查</strong>{esc(urgent["question"])}</a>'
                )
        out.append("</div>")
    out.append("</div>")
    if intro["status"] == "ready":
        out.append(switches(profiles))
    return "".join(out) + "</section>"


def intro_section(intro, accepted):
    out = [
        '<section aria-labelledby="intro-heading"><div class="section-head"><h2 id="intro-heading">引言四项改稿建议</h2></div>'
    ]
    if intro["status"] != "ready":
        return "".join(out) + '<p class="no-data">本次无可核的引言分项。</p></section>'
    cells = rubric_cells()
    out.append('<div class="intro-grid">')
    for i, (dim, title) in enumerate(INTRO.items()):
        item = intro["items"][dim]
        score = item["score"]
        difference = score - accepted["dims"][i]
        out.append(
            f'<article class="panel"><div class="item-head"><h3>{"①②③④"[i]} {esc(title)}</h3>'
            f'<span class="grade">{score:g} <small>/ 4</small></span></div>'
            f'<p class="delta">与顶会录用均值 {accepted["dims"][i]:.2f} 相差 {difference:+.2f} 分</p>'
            f'<p><span class="label">主要保留</span>{esc(item["reservation"])}</p>'
            f'<p class="action"><span class="label">改写建议</span>{esc(item["revision"])}</p>'
        )
        if dim == "mechanism" and intro["mechanism_tip"]:
            out.append('<p class="tip">' + esc(intro["mechanism_tip"]) + "</p>")
        out.extend(
            [
                score_drawer(cells, i, score),
                quote_drawer(item["citations"]),
                "</article>",
            ]
        )
    return "".join(out) + "</div></section>"


def open_standards(label, style):
    return f'<button type="button" class="{style}" data-standards aria-haspopup="dialog" aria-controls="standards">{label}</button>'


def body_section(body, records):
    if body["status"] == "not_requested":
        return ""
    out = [
        '<section aria-labelledby="body-heading"><div class="section-head"><h2 id="body-heading">正文风险自查清单</h2>',
        open_standards("为什么正文风险不扣总分？", "quiet"),
        "</div>",
    ]
    if body["status"] != "ready":
        return (
            "".join(out)
            + '<p class="no-data">'
            + esc(public_reason(body["reason"]))
            + "</p></section>"
        )
    targets = body["targets"]
    out.append(
        f'<details class="targets"><summary>查看正文核查所依据的 {len(targets)} 条引言承诺</summary><ol>'
    )
    for c in targets:
        out.append("<li>" + esc(c["claim"]) + citation_cards([c["citation"]]) + "</li>")
    out.append('</ol></details><div class="risk-list">')
    for axis, anchor, f in records:
        level = f["level"]
        badges = "".join(
            f'<span class="block">{esc(b)}</span>'
            for b in dict.fromkeys(c["block"] for c in f["citations"])
        )
        out.append(
            f'<article class="risk {level}" id="{anchor}" data-level="{level}" tabindex="-1"><div class="heading-meta">'
            f'<span class="level" title="{esc(LEVELS[level])}">{SHORT_LEVEL[level]}</span><span class="muted">{esc(AXES[axis])}</span>'
            f'<span class="refs-badges">{badges}</span></div><h3>{esc(f["question"])}</h3>'
            f'<p class="risk-action"><b>→ 核查动作</b>　{esc(f["action"])}</p>{quote_drawer(f["citations"], expanded=level == "high")}</article>'
        )
    return "".join(out) + "</div></section>"


def bar_chart(title, rows, random=False):
    width = 220
    x = 142
    h = 30 * len(rows) + 40
    out = [
        f'<svg class="bars" viewBox="0 0 430 {h}" role="img" aria-label="{title}"><title>{title}</title>'
    ]
    for i, (label, value) in enumerate(rows):
        y = 18 + i * 30
        out.append(
            f'<text x="1" y="{y + 5}" font-size="13">{label}</text><rect x="{x}" y="{y - 6}" width="{width}" height="11" rx="3" fill="#edf1f0"/>'
            f'<rect x="{x}" y="{y - 6}" width="{width * value / 100:g}" height="11" rx="3" fill="{"#0d5c63" if i == 0 else "#789493"}"/>'
            f'<text x="374" y="{y + 5}" font-size="13">{value:.1f}%</text>'
        )
    if random:
        xx = x + width / 2
        out.append(
            f'<path d="M{xx} 3V{h - 26}" stroke="#5b5854" stroke-dasharray="3 3"/><text x="{xx}" y="{h - 8}" text-anchor="middle" font-size="11">50% 随机</text>'
        )
    return "".join(out) + "</svg>"


def standards(profiles, accepted):
    source = "".join(
        f"<li>{esc(p['label'])} · {p['n']} 篇 · {esc(p['model'])}。{esc(p['source_note'])}</li>"
        for p in profiles
    )
    cutoff = next(
        i / 2
        for i in range(33)
        if sum(accepted["total_histogram"][: i + 1]) >= 0.9 * accepted["n"]
    )
    return "".join(
        [
            (
                '<dialog id="standards" aria-labelledby="standards-title"><div class="modal-head"><h2 id="standards-title">公开评分标准与实证依据</h2>'
                '<button type="button" class="modal-close" data-close autofocus aria-label="关闭评分标准">关闭</button></div><div class="modal-body">'
            ),
            "<h3>引言总分怎样算</h3><p>四项围绕同一条主张，各取 0–4 分，只凭引言原句作证。四项等权相加，满分 16。每张卡片都能展开查看本项分档及本稿命中档。</p>",
            "<h3>为什么正文风险不扣总分？</h3><p>同批匿名稿上，按四项正文核查加总后，区分录用与拒稿的表现更弱。正文疑点单独列给作者核实，避免一个可修笔误拖低整稿分数。</p>",
            bar_chart(
                "匿名顶会录拒排对率",
                [
                    ("引言四项", 72.3),
                    ("全文直读", 71.2),
                    ("引言直读", 66.9),
                    ("旧正文扣分（已弃用）", 65.4),
                ],
                True,
            ),
            '<p class="figure-note">111 篇共同有效历史稿；420 对同届录用和拒稿稿件，同分计半。65.4% 对应四项正文核查加总。另一种正文综合打分为 67.1%。</p>',
            "<h3>引文对判断的支持率</h3>",
            bar_chart(
                "引文证据独立复核支持率",
                [
                    ("引言分项原句", 90.6),
                    ("正文核查引用", 89.0),
                    ("直接读引言（黑盒）", 12.5),
                ],
            ),
            '<p class="figure-note">独立模型请求复核。引言分项 174/192，正文核查 170/191，直接读引言 6/48。抽查对象和分母不同，支持率衡量引用能否支撑该次判断。</p>',
            "<h3>雷达图的参考样本</h3><ul>",
            source,
            "</ul>",
            f"<p>录用样本总分第 90 百分位为 {cutoff:g}/16，同分稿可能跨过前 10% 的边界。首屏比例按严格低于本稿的篇数计算。开发集的分档按发表场所划分，每档送评 30 篇，均值只用有效评分。各档跨学科、样本较小，差异也受抽样构成影响。</p>",
            "<h3>适用边界</h3><p>区分录用和拒稿，比区分录用稿内部档次容易。另一模型 gpt-6.2-astra 在 ICLR 2026 的 252 篇共同有效稿上，区分 Oral 与 Poster 的实测排对率为 60.8%。这些群体结果不能换算成单篇录用概率。</p>",
            "<p>评测、资源或理论稿在②作用机制项可能被低估。正文高风险也可能放大可修的符号问题，请结合出处和核查动作判断。</p></div></dialog>",
        ]
    )


def html_report(r):
    validate(r)
    profiles = read_profiles()
    accepted = next(p for p in profiles if p["id"] == "accepted")
    records = risk_list(r["body"])
    audit = "".join(
        '<p class="receipt">' + esc(text) + "</p>" for _, text in content(r)[2][2]
    )
    return "".join(
        [
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">",
            "<title>作者改稿报告</title><style>",
            (ASSETS / "report.css").read_text(encoding="utf-8"),
            "</style></head><body><main>",
            '<header class="mast"><div><h1>作者改稿报告</h1><p class="caption">I=引言段 · B=正文段</p></div>',
            open_standards("公开评分标准与实证依据", "info"),
            "</header>",
            overview(r["intro"], records, profiles, accepted),
            intro_section(r["intro"], accepted),
            body_section(r["body"], records),
            '<details class="audit"><summary>技术审计与回执</summary><p class="receipt">稿件 ',
            esc(r["source_id"]),
            " · Schema v",
            esc(r["schema_version"]),
            "</p>",
            audit,
            "</details>",
            "</main>",
            standards(profiles, accepted),
            '<script type="text/javascript">',
            (ASSETS / "report.js").read_text(encoding="utf-8"),
            "</script></body></html>\n",
        ]
    )


def save(report, out):
    out = Path(out)
    files = {
        "report.json": json.dumps(
            validate(report), ensure_ascii=False, allow_nan=False, indent=2
        )
        + "\n",
        "report.md": markdown(report),
        "report.html": html_report(report),
    }
    for name, raw in files.items():
        write_bytes(out / name, raw.encode("utf-8"))
