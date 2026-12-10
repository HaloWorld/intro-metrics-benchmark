"""Render the same validated three sections as Markdown and self-contained HTML."""

import html
import json
import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import NamedTuple

from .model import AXES, INTRO, LEVELS, validate
from .references import read_profiles, rubric_cells, standing
from .rubric import STANDARD
from .storage import write_bytes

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
    "sync": "本次同步提交",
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


def md_safe(s):
    s = html.escape(s, quote=False)
    return re.sub(r"([\\\[\]()*_~\x60#!|])", r"\\\1", s).replace("\n", " ")


ASSETS = Path(__file__).parent
URGENCY = ("high", "minor", "external", "clear")
SHORT_LEVEL = {
    "high": "高风险",
    "minor": "次要提醒",
    "external": "主文未展开",
    "clear": "未见缺口",
}
esc = html.escape
NUMBERS = "①②③④"
SHORT_INTRO = dict(zip(INTRO, ("前作推进", "作用机制", "证据匹配", "问题分量")))
BLOCK_LABELS = {"I": "引言段", "B": "正文段", "A": "归档引言段"}
BLOCK_KEY = "I=引言段 · B=正文段 · A=归档引言段"
STANDING_NOTE = "这是本稿引言分在录用样本中的位置，不是录用概率。"


def metadata(report):
    parts = [
        "稿件 " + report["source_id"][:8],
        "Schema v" + report["schema_version"],
        "仅引言" if report["mode"] == "intro" else "全文",
    ]
    if report.get("generated_at"):
        parts.append("生成于 " + report["generated_at"])
    return " · ".join(parts)


def split_title(question):
    """Return the short heading and remaining text, or keep the whole question."""
    cut = re.search("[？：。]", question[:40])
    if cut:
        title_end = cut.end() if cut[0] == "？" else cut.start()
        title = question[:title_end].strip()
        if title:
            return title, question[cut.end():].strip()
    return None, question


def finding_text(axis, finding):
    if finding.get("title"):
        return finding["title"], finding["question"]
    title, text = split_title(finding["question"])
    return title or AXES[axis], text


def target_numbers(finding, targets):
    if "targets" in finding:
        refs = set(finding["targets"])
    else:
        refs = set(re.findall(
            r"(?<![A-Za-z0-9_])[IAB][0-9]{3,}(?![A-Za-z0-9_])",
            finding["question"] + " " + finding["action"],
        ))
    return [
        i for i, t in enumerate(targets, 1)
        if i in refs or t["citation"]["block"] in refs
    ]


def intro_margins(intro, accepted):
    if intro["status"] != "ready":
        return {}
    return {
        dim: Decimal(str(intro["items"][dim]["score"])) - Decimal(str(mean))
        for dim, mean in zip(INTRO, accepted["dims"])
    }


def delta_text(margin):
    if abs(margin) < Decimal(".005"):
        return "与录用均值持平"
    direction = "高" if margin > 0 else "低"
    value = abs(margin).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    return f"比录用均值{direction} {value}"


def risk_list(body):
    if body["status"] != "ready":
        return []
    records = [
        (axis, f"risk-{axis}-{i + 1}", f)
        for axis in AXES
        for i, f in enumerate(body["items"][axis])
    ]
    return sorted(records, key=lambda rec: URGENCY.index(rec[2]["level"]))


class Priority(NamedTuple):
    anchor: str
    title: str
    basis: str


def top_three(intro, body, accepted):
    margins = intro_margins(intro, accepted)
    intro_rows = [
        Priority(
            f"intro-{dim}",
            f"{NUMBERS[list(INTRO).index(dim)]} {SHORT_INTRO[dim]} {intro['items'][dim]['score']:g}/4",
            delta_text(margins[dim]),
        )
        for dim in sorted(margins, key=margins.get)
    ]
    high, minor = [], []
    for axis, anchor, finding in risk_list(body):
        level = finding["level"]
        if level in ("high", "minor"):
            row = Priority(anchor, finding_text(axis, finding)[0], f"{SHORT_LEVEL[level]} · {AXES[axis]}")
            (high if level == "high" else minor).append(row)
    if high:
        return (high + intro_rows)[:3]
    alternating = []
    for i in range(3):
        for rows in (intro_rows, minor):
            if i < len(rows):
                alternating.append(rows[i])
    return alternating[:3]


def body_summary(body, counts):
    if body["status"] == "not_requested":
        return "本次仅评引言，正文未检查。"
    if body["status"] == "withheld":
        return "正文核查未完成。"
    if counts["high"]:
        return f"正文发现 {counts['high']} 项高风险问题，请先核实"
    return f"正文未发现高风险问题（另有 {counts['minor']} 项次要提醒）"


def standing_text(intro, accepted):
    lower, ties, n = standing(intro["total"], accepted)
    return f"高于 {100 * lower / n:.1f}% 的顶会录用样本（{lower}/{n} 篇，另有 {ties} 篇同分）。"


def block_badge(block):
    return f'<span class="block" title="{BLOCK_LABELS[block[0]]}">{esc(block)}</span>'


def citation_text(citation, escape):
    quote = citation["quote"]
    context = citation.get("context", "")
    start = citation.get("quote_start_in_context")
    end = citation.get("quote_end_in_context")
    if context and (start is None or end is None):
        start = context.find(quote)
        end = start + len(quote)
    line_break = r"\s*\n\s*"

    def clean(text):
        return escape(re.sub(line_break, " ", text))

    if context and 0 <= start < end <= len(context) and context[start:end] in quote:
        # Assign a folded run of whitespace to one side of the highlight.
        for run in re.finditer(line_break, context):
            if run.start() < start < run.end():
                start = run.start()
            if run.start() < end < run.end():
                end = run.end()
        return clean(context[:start]) + "<mark>" + clean(context[start:end]) + "</mark>" + clean(context[end:])
    return clean(quote)


def citation_cards(citations):
    out = []
    for c in citations:
        hover, detail = "", ""
        if c["kind"] == "text":
            hover = f' title="字符 {c["start"]}–{c["end"]}"'
        else:
            detail = f'<span>原图 · 文件指纹 {esc(c["source_sha256"][:12])}</span>'
        out.append(
            f'<figure class="citation"><figcaption class="citation-head"{hover}>{block_badge(c["block"])}{detail}</figcaption>'
            f'<blockquote>{citation_text(c, esc)}</blockquote></figure>'
        )
    return "".join(out) + f'<p class="block-key">{BLOCK_KEY}</p>'


def quote_drawer(citations, *, expanded=False):
    return (
        f'<details class="drawer citations"{" open" if expanded else ""}><summary>查看原文依据'
        f"（{len(citations)} 处）</summary>{citation_cards(citations)}</details>"
    )


RUBRIC_NOTE = "半分须有超过低一档的原句证据，并指出上档尚缺的一环。"


def grade_rows(cells, index, score):
    for point, row in enumerate(cells):
        yield point, row[index]
        if score == point + 0.5:
            yield score, f"已满足 {point} 分条件，且原句有进一步的证据；距 {point + 1} 分还差一个能具体指出的环节。"


def score_drawer(cells, index, score):
    out = ['<details class="drawer grading"><summary>本项 0–4 分判定标准</summary><ul class="rubric">']
    for point, text in grade_rows(cells, index, score):
        hit = ' class="current" aria-current="true"' if score == point else ""
        out.append(f"<li{hit}><b>{point:g} 分</b><span>{esc(text)}</span></li>")
    out.append(f'</ul><p class="rubric-note">{RUBRIC_NOTE}</p></details>')
    return "".join(out)


def dot_plot(items, profiles, *, dimension=None):
    mini = dimension is not None
    dims = [dimension] if mini else list(INTRO)
    if mini:
        profiles = [p for p in profiles if p["id"] in ("accepted", "rejected")]
    indices = [list(INTRO).index(d) for d in dims]
    left, right = (6, 118) if mini else (72, 310)
    width, height = (124, 26) if mini else (340, 162)
    ys = [13] if mini else [36, 72, 108, 144]

    def x(value):
        return left + (right - left) * value / 4

    ident = f"dot-{dimension}" if mini else "dot"
    desc = []
    for dim, i in zip(dims, indices):
        refs = "，".join(f"{p['label']} {p['dims'][i]:.2f}" for p in profiles)
        desc.append(f"{SHORT_INTRO[dim]}：本稿 {items[dim]['score']:g}，{refs}。")
    out = [
        f'<svg class="{"mini-plot" if mini else "dot-plot"}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="{ident}-title {ident}-desc">',
        f'<title id="{ident}-title">{SHORT_INTRO[dimension] if mini else "引言四项"}得分与参考均值</title>',
        f'<desc id="{ident}-desc">{esc("".join(desc))}</desc>',
    ]
    if not mini:
        for step in range(9):
            at = x(step / 2)
            out.append(f'<path class="plot-grid" d="M{at:g} 21V153"/>')
            if step % 2 == 0:
                out.append(f'<text class="tick-label" x="{at:g}" y="14" text-anchor="middle">{step // 2}</text>')
    for dim, y in zip(dims, ys):
        out.append(f'<path class="plot-track" d="M{left} {y}H{right}"/>')
        if not mini:
            out.append(f'<text class="axis-label" x="0" y="{y+5}">{SHORT_INTRO[dim]}</text>')
    for i, p in enumerate(profiles):
        # Opposite sides of the baseline keep close reference means distinguishable.
        attrs = "" if mini else f' id="line-{p["id"]}" class="ref-layer"'
        hidden = " hidden" if not mini and not p["default_on"] else ""
        out.append(f'<g{attrs}{hidden}><title>{esc(p["label"])}</title>')
        for index, y in zip(indices, ys):
            at = x(p["dims"][index])
            start, end = (y - 10, y) if i % 2 == 0 else (y, y + 10)
            out.append(
                f'<path d="M{at:.2f} {start}V{end}" stroke="{p["color"]}" stroke-width="3" '
                f'stroke-dasharray="{p["dash"] or "none"}"/>'
            )
        out.append("</g>")
    for dim, y in zip(dims, ys):
        score = items[dim]["score"]
        at = x(score)
        out.append(f'<circle class="plot-point" cx="{at:g}" cy="{y}" r="{3.6 if mini else 4.5}"/>')
        if not mini:
            out.append(f'<text class="point-label" x="{at+8:g}" y="{y+5}">{score:g}</text>')
    return "".join(out) + "</svg>"


def swatch(color=None, dash=""):
    shape = (
        f'<path d="M6 1V13" stroke="{color}" stroke-width="3" stroke-dasharray="{dash or "none"}"/>'
        if color else '<circle class="plot-point" cx="6" cy="7" r="4"/>'
    )
    return f'<svg class="swatch" viewBox="0 0 12 14" aria-hidden="true">{shape}</svg>'


def profile_numbers(profile):
    return " / ".join(f"{x:.2f}" for x in profile["dims"])


def switches(profiles):
    out = [
        '<div class="profile-controls"><fieldset><legend class="sr">点图参考组，多选</legend><div class="switches">',
        '<span class="self-key">' + swatch() + "本稿</span>",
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
        out.append(
            f'<li id="note-{p["id"]}"{hidden}><b>{esc(p["label"])}</b> · {p["n"]} 篇 · 从上到下 {profile_numbers(p)} · 总分均值 {p["total_mean"]:.2f}。{esc(p["source_note"])}</li>'
        )
    return (
        "".join(out)
        + '</ul><p id="no-comparison" class="muted" hidden>当前仅显示本稿。</p></div>'
    )


def open_standards(label, style):
    return f'<button type="button" class="{style}" data-standards aria-haspopup="dialog" aria-controls="standards">{label}</button>'


def overview(report, profiles, accepted, records, priorities):
    intro, body = report["intro"], report["body"]
    counts = Counter(f["level"] for _, _, f in records)
    out = ['<section class="hero" id="overview" aria-label="本稿总览"><div class="hero-grid"><div class="hero-score">']
    if intro["status"] == "ready":
        out.extend([
            f'<div class="score-head"><span class="score">{intro["total"]:g} <small>/ 16</small></span><span class="muted">引言总分</span></div>',
            f'<p class="standing">{standing_text(intro, accepted)}</p><p class="standing-note">{STANDING_NOTE}</p>',
            dot_plot(intro["items"], profiles),
        ])
    else:
        out.append(f'<h2>引言评分暂缺</h2><p class="no-data">{esc(public_reason(intro["reason"]))}</p>')
    out.append('</div><div class="hero-summary">')
    if intro["status"] == "ready":
        out.append(f'<h2>核心主张</h2><blockquote class="claim">{esc(intro["claim"])}</blockquote>')
    out.append(f'<section id="priorities"><h2>优先改动 Top 3</h2><p class="conclusion">{body_summary(body, counts)}</p>')
    if counts:
        out.append('<div class="counts" aria-label="正文核查发现数">' + "".join(
            f'<span class="count {k}">{SHORT_LEVEL[k]} {counts[k]}</span>'
            for k in URGENCY if counts[k]
        ) + "</div>")
    if priorities:
        out.append('<ol class="priorities">')
        for anchor, title, basis in priorities:
            out.append(f'<li><a href="#{anchor}" title="{esc(title)}">{esc(title)}</a><span>{esc(basis)}</span></li>')
        out.append("</ol>")
    else:
        out.append('<p class="no-data">现有结果中没有可列的优先项。</p>')
    out.append("</section></div></div>")
    if intro["status"] == "ready":
        out.append(switches(profiles))
    return "".join(out) + "</section>"


def score_units(score):
    cells = []
    for n in range(4):
        state = "full" if score >= n + 1 else "half" if score > n else "empty"
        cells.append(f'<i class="{state}"></i>')
    return '<span class="score-units" aria-hidden="true">' + "".join(cells) + "</span>"


def intro_section(intro, profiles, accepted):
    out = ['<section aria-labelledby="intro-heading"><div class="section-head"><h2 id="intro-heading">引言四项改稿建议</h2></div>']
    if intro["status"] != "ready":
        return "".join(out) + '<p class="no-data">本次无可核的引言分项。</p></section>'
    cells = rubric_cells()
    margins = intro_margins(intro, accepted)
    weakest = min(margins, key=margins.get)
    out.append('<div class="intro-grid">')
    for i, (dim, name) in enumerate(INTRO.items()):
        item = intro["items"][dim]
        score = item["score"]
        weak = dim == weakest
        tag = '<span class="weak-label">最弱项</span>' if weak else ""
        out.extend([
            f'<article class="panel{" weakest" if weak else ""}" id="intro-{dim}" tabindex="-1"><div class="item-head"><h3>{NUMBERS[i]} {name}</h3>{tag}</div>',
            f'<div class="score-row"><div><span class="grade">{score:g} <small>/ 4</small></span>{score_units(score)}</div>',
            dot_plot(intro["items"], profiles, dimension=dim),
            f'</div><p class="delta">{delta_text(margins[dim])}</p>',
            f'<p><span class="label">主要保留</span>{esc(item["reservation"])}</p>',
            f'<p class="action"><span class="label">改写建议</span>{esc(item["revision"])}</p>',
        ])
        if dim == "mechanism" and intro["mechanism_tip"]:
            out.append(f'<p class="tip">{esc(intro["mechanism_tip"])}</p>')
        out.extend([score_drawer(cells, i, score), quote_drawer(item["citations"]), "</article>"])
    return "".join(out) + "</div></section>"


def finding_card(axis, anchor, finding, targets):
    level = finding["level"]
    title, text = finding_text(axis, finding)
    badges = "".join(block_badge(b) for b in dict.fromkeys(c["block"] for c in finding["citations"]))
    links = "".join(
        f'<a class="target-link" href="#target-{i}">对应承诺 {NUMBERS[i-1]}</a>'
        for i in target_numbers(finding, targets)
    )
    meta = (
        f'<div class="heading-meta"><span class="level" title="{esc(LEVELS[level])}">{SHORT_LEVEL[level]}</span>'
        f'<span class="muted">{esc(AXES[axis])}</span><span class="refs-badges">{badges}</span>{links}</div>'
    )
    detail = f'<p class="risk-explanation">{esc(text)}</p>' if text else ""
    action = f'<p class="risk-action"><b>核查动作</b>　{esc(finding["action"])}</p>'
    if level == "clear":
        return (
            f'<li id="{anchor}" data-level="clear"><details class="drawer clear-entry"><summary>{esc(title)}</summary>'
            f'{meta}{detail}{action}{citation_cards(finding["citations"])}</details></li>'
        )
    return (
        f'<article class="risk {level}" id="{anchor}" data-level="{level}" tabindex="-1">{meta}<h3>{esc(title)}</h3>'
        f'{detail}{action}{quote_drawer(finding["citations"], expanded=level == "high")}</article>'
    )


def body_section(body, records):
    if body["status"] == "not_requested":
        return ""
    out = [
        '<section aria-labelledby="body-heading"><div class="section-head"><h2 id="body-heading">正文风险自查清单</h2>',
        open_standards("为什么正文风险不扣总分？", "quiet"), "</div>",
    ]
    if body["status"] != "ready":
        return "".join(out) + f'<p class="no-data">{esc(public_reason(body["reason"]))}</p></section>'
    targets = body["targets"]
    out.append(f'<details class="targets"><summary>本次正文核查对照的 {len(targets)} 条引言承诺</summary><ol>')
    for i, t in enumerate(targets, 1):
        out.append(f'<li id="target-{i}" tabindex="-1">{esc(t["claim"])}{citation_cards([t["citation"]])}</li>')
    out.append('</ol></details><div class="risk-list">')
    clear = []
    for axis, anchor, finding in records:
        card = finding_card(axis, anchor, finding, targets)
        (clear if finding["level"] == "clear" else out).append(card)
    if clear:
        out.extend([f'<details class="clear-group"><summary>已核查、未见缺口（{len(clear)}）</summary><ul>', *clear, "</ul></details>"])
    return "".join(out) + "</div></section>"


def fee_text(amount):
    if amount is None:
        return "金额待核"
    value = Decimal(amount)
    return "<$0.01" if value < Decimal(".01") else f"${value.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)}"


def table(headers, rows, *, md, fees=False):
    if md:
        out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    else:
        out = ['<div class="table-scroll"><table><thead><tr>' + "".join(
            f'<th scope="col">{esc(label)}</th>' for label in headers
        ) + "</tr></thead><tbody>"]
    for row in rows:
        cells = []
        for i, value in enumerate(row):
            hover = ""
            if fees and i == len(row) - 1:
                hover = f' title="${esc(value)}"' if value is not None else ""
                text = esc(fee_text(value))
            else:
                text = md_safe(value) if md else esc(value)
            if md:
                cells.append(f"<span{hover}>{text}</span>" if hover else text)
            else:
                cells.append(f"<td{hover}>{text}</td>")
        out.append("| " + " | ".join(cells) + " |" if md else "<tr>" + "".join(cells) + "</tr>")
    return "\n".join(out) if md else "".join(out) + "</tbody></table></div>"


def check_notes(quality):
    def sentences(part):
        return dict.fromkeys(
            s.strip() for note in quality[part]["notes"]
            for s in re.split(r"(?<=[。！？])|(?<=[.!?])\s+", note) if s.strip()
        )

    intro, body = sentences("introduction"), sentences("body")
    return [
        *(("引言与正文", s) for s in intro if s in body),
        *(("引言", s) for s in intro if s not in body),
        *(("正文", s) for s in body if s not in intro),
    ]


def receipt_rows(billing):
    def inputs(n, read, written):
        return f"{n}（缓存读 {read}、写 {written}）"

    new_read = new_written = 0
    for receipt in billing["receipts"]:
        usage = receipt["usage"]
        in_tokens = out_tokens = "用量待核"
        if usage is not None:
            read, written = usage["cached_input_tokens"], usage["cache_write_tokens"]
            in_tokens = inputs(usage["input_tokens"], read, written)
            out_tokens = str(usage["output_tokens"])
            if receipt["origin"] in ("sync", "batch"):
                new_read += read
                new_written += written
        yield (
            STAGE[receipt["stage"]],
            ORIGIN[receipt["origin"]] + " · " + receipt.get("transport", "batch").title(),
            receipt["model"] + " / medium", in_tokens, out_tokens, receipt["usd"],
        )
    yield (
        "合计（本次新增）", "—", "—", inputs(billing["new_input_tokens"], new_read, new_written),
        str(billing["new_output_tokens"]), billing["new_usd"],
    )


def audit(report, *, md=False):
    quality = report["quality"]
    out = []

    def paragraph(text):
        out.append(md_safe(text) if md else f'<p class="receipt">{esc(text)}</p>')

    paragraph("稿件 " + report["source_id"])
    checks = [
        (name, CHECK_LABEL[quality[key]["anonymity"]], CHECK_LABEL[quality[key]["completeness"]])
        for key, name in (("introduction", "引言"), ("body", "正文"))
    ]
    out.append(table(("范围", "匿名检查", "完整度检查"), checks, md=md))
    for scope, note in check_notes(quality):
        paragraph(f"{scope}　{note}")
    for module in (report["intro"], report["body"]):
        if module["status"] == "withheld":
            paragraph("缺测原由　" + module["reason"])
    cs = quality["citations"]
    paragraph(
        f"唯一回指　{cs['text_verified']} 次文字引用通过，{cs['figure_verified']} 次图像引用按图块及文件指纹通过，"
        f"{cs['failed']} 次未通过。多项共用一处时分别计次。"
    )
    for issue in cs["issues"]:
        paragraph(issue)
    paragraph("各行列出原回执的用量和费用。合计只计入本次新增。")
    out.append(table(
        ("阶段", "来源", "模型", "输入 tokens", "输出 tokens", "费用"),
        receipt_rows(quality["billing"]), md=md, fees=True,
    ))
    return "\n\n".join(out) if md else "".join(out)


def bar_chart(title, rows, random=False):
    width = 195
    x = 170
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
            f'<path d="M{xx} 3V{h - 26}" stroke="#5b5854" stroke-dasharray="3 3"/><text x="{xx}" y="{h - 8}" text-anchor="middle" font-size="13">50% 随机</text>'
        )
    return "".join(out) + "</svg>"


def standards(profiles, accepted, *, md=False):
    evidence = json.loads((STANDARD / "validation.json").read_bytes())
    cutoff = next(
        i / 2
        for i in range(33)
        if sum(accepted["total_histogram"][: i + 1]) >= 0.9 * accepted["n"]
    )
    def heading(text):
        return "### " + text if md else f"<h3>{text}</h3>"

    def paragraph(text):
        return md_safe(text) if md else f"<p>{esc(text)}</p>"

    def chart(key):
        data = evidence[key]
        if md:
            rows = [(label, f"{v:.1f}%") for label, v in data["series"]]
            if key == "outcomes":
                rows.append(("随机", "50%"))
            return table(("比较", data["title"]), rows, md=True)
        return bar_chart(data["title"], data["series"], key == "outcomes")

    title = "公开评分标准与实证依据"
    source = [f"{p['label']} · {p['n']} 篇 · {p['model']}。{p['source_note']}" for p in profiles]
    out = [
        f'<details><summary>{title}</summary>' if md else (
            f'<dialog id="standards" aria-labelledby="standards-title"><div class="modal-head"><h2 id="standards-title">{title}</h2>'
            '<button type="button" class="modal-close" data-close autofocus aria-label="关闭评分标准">关闭</button></div><div class="modal-body">'
        ),
        heading("引言总分怎样算"),
        paragraph("四项围绕同一条主张，各取 0–4 分，只凭引言原句作证。四项等权相加，满分 16。每张卡片都能展开查看本项分档及本稿命中档。"),
        heading("为什么正文风险不扣总分？"),
        paragraph("同批匿名稿上，按四项正文核查加总后，区分录用与拒稿的表现更弱。正文疑点单独列给作者核实，避免一个可修笔误拖低整稿分数。"),
        chart("outcomes"), paragraph(evidence["outcomes"]["note"]),
        heading("引文对判断的支持率"), chart("quote_support"), paragraph(evidence["quote_support"]["note"]),
        heading("点图的参考样本"),
        "\n".join("- " + md_safe(s) for s in source) if md else "<ul>" + "".join(f"<li>{esc(s)}</li>" for s in source) + "</ul>",
        paragraph(f"录用样本总分第 90 百分位为 {cutoff:g}/16，同分稿可能跨过前 10% 的边界。首屏比例按严格低于本稿的篇数计算。开发集的分档按发表场所划分，每档送评 30 篇，均值只用有效评分。各档跨学科、样本较小，差异也受抽样构成影响。"),
        heading("适用边界"),
        paragraph("区分录用和拒稿，比区分录用稿内部档次容易。另一模型 gpt-6.2-astra 在 ICLR 2026 的 252 篇共同有效稿上，区分 Oral 与 Poster 的实测排对率为 60.8%。这些群体结果不能换算成单篇录用概率。"),
        paragraph("评测、资源或理论稿在②作用机制项可能被低估。正文高风险也可能放大可修的符号问题，请结合出处和核查动作判断。"),
        "</details>" if md else "</div></dialog>",
    ]
    return ("\n\n" if md else "").join(out)


def md_citations(citations):
    out = []
    for c in citations:
        label = c["block"]
        if c["kind"] == "figure":
            label += " · 原图 " + c["source_sha256"][:12]
        out.append(f'> **{label}**　{citation_text(c, md_safe)}')
    return "\n\n".join([*out, BLOCK_KEY])


def md_intro(intro, accepted):
    out = ["## 引言四项改稿建议"]
    if intro["status"] != "ready":
        return [*out, "引言分暂缺。" + md_safe(public_reason(intro["reason"]))]
    margins = intro_margins(intro, accepted)
    weakest = min(margins, key=margins.get)
    cells = rubric_cells()
    for i, (dim, name) in enumerate(INTRO.items()):
        item = intro["items"][dim]
        score = item["score"]
        out.extend([
            f'<a id="intro-{dim}"></a>', f"### {NUMBERS[i]} {name}　{score:g} / 4",
            ("**最弱项** · " if dim == weakest else "") + delta_text(margins[dim]),
            "**主要保留**　" + md_safe(item["reservation"]), "**改写建议**　" + md_safe(item["revision"]),
        ])
        if dim == "mechanism" and intro["mechanism_tip"]:
            out.append(md_safe(intro["mechanism_tip"]))
        out.extend([
            "<details><summary>本项 0–4 分判定标准</summary>",
            table(("分档", "标准"), [
                (f"{point:g} 分" + ("（本稿）" if point == score else ""), text)
                for point, text in grade_rows(cells, i, score)
            ], md=True), RUBRIC_NOTE, "</details>",
            "<details><summary>查看原文依据</summary>", md_citations(item["citations"]), "</details>",
        ])
    return out


def md_body(body, records):
    if body["status"] == "not_requested":
        return []
    out = ["## 正文风险自查清单"]
    if body["status"] != "ready":
        return [*out, md_safe(public_reason(body["reason"]))]
    targets = body["targets"]
    out.append(f"<details><summary>本次正文核查对照的 {len(targets)} 条引言承诺</summary>")
    for i, target in enumerate(targets, 1):
        out.extend([f'<a id="target-{i}"></a>', f'{NUMBERS[i-1]} {md_safe(target["claim"])}', md_citations([target["citation"]])])
    out.append("</details>")
    clear = []
    for axis, anchor, f in records:
        title, text = finding_text(axis, f)
        links = " · ".join(f"[对应承诺 {NUMBERS[i-1]}](#target-{i})" for i in target_numbers(f, targets))
        level = f["level"]
        rows = clear if level == "clear" else out
        rows.append(f'<a id="{anchor}"></a>')
        rows.append(f"<details><summary>{esc(title)}</summary>" if level == "clear" else "### " + md_safe(title))
        rows.append(" · ".join(filter(None, [LEVELS[level], AXES[axis], links])))
        if text:
            rows.append(md_safe(text))
        rows.extend(["**核查动作**　" + md_safe(f["action"]), md_citations(f["citations"])])
        if level == "clear":
            rows.append("</details>")
    if clear:
        n = sum(f["level"] == "clear" for _, _, f in records)
        out.extend([f"<details><summary>已核查、未见缺口（{n}）</summary>", *clear, "</details>"])
    return out


def markdown(r):
    validate(r)
    intro, body = r["intro"], r["body"]
    profiles = read_profiles()
    accepted = next(p for p in profiles if p["id"] == "accepted")
    records = risk_list(body)
    counts = Counter(f["level"] for _, _, f in records)
    out = ["# 作者改稿报告", metadata(r)]
    if intro["status"] == "ready":
        out.extend([
            f'**引言总分　{intro["total"]:g} / 16**', standing_text(intro, accepted), STANDING_NOTE,
            "## 核心主张", "> " + md_safe(intro["claim"]),
        ])
    out.extend(["## 优先改动 Top 3", body_summary(body, counts)])
    if counts:
        out.append(" · ".join(f"{SHORT_LEVEL[k]} {counts[k]}" for k in URGENCY if counts[k]))
    priorities = top_three(intro, body, accepted)
    out.append("\n".join(
        f"{i}. [{md_safe(row.title)}](#{row.anchor})　{row.basis}"
        for i, row in enumerate(priorities, 1)
    ) or "现有结果中没有可列的优先项。")
    if intro["status"] == "ready":
        out.extend([
            "<details><summary>引言四项得分与参考均值</summary>",
            table(("参考组", "篇数", *SHORT_INTRO.values(), "总分"), [
                ("本稿", "1", *(f"{intro['items'][d]['score']:g}" for d in INTRO), f"{intro['total']:g}"),
                *((p["label"], str(p["n"]), *(f"{x:.2f}" for x in p["dims"]), f"{p['total_mean']:.2f}") for p in profiles),
            ], md=True), "</details>",
        ])
    out.extend(md_intro(intro, accepted))
    out.extend(md_body(body, records))
    out.extend(["<details><summary>技术审计与回执</summary>", audit(r, md=True), "</details>", standards(profiles, accepted, md=True)])
    return "\n\n".join(out) + "\n"


def html_report(r):
    validate(r)
    profiles = read_profiles()
    accepted = next(p for p in profiles if p["id"] == "accepted")
    records = risk_list(r["body"])
    nav = [("overview", "总览"), ("priorities", "优先改动"), ("intro-heading", "引言四项")]
    if r["body"]["status"] == "ready":
        nav.append(("body-heading", "正文核查"))
    nav.append(("audit", "技术审计"))
    return "".join([
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">",
        f'<title>作者改稿报告 · {esc(r["source_id"][:8])}</title><style>',
        (ASSETS / "report.css").read_text(encoding="utf-8"), "</style></head><body><main>",
        f'<header class="mast"><div><h1>作者改稿报告</h1><p class="caption">{esc(metadata(r))}</p></div>',
        open_standards("公开评分标准与实证依据", "info"), "</header>",
        '<nav class="section-nav" aria-label="报告章节"><div class="nav-links">',
        "".join(f'<a href="#{anchor}">{label}</a>' for anchor, label in nav),
        '</div><button type="button" data-expand aria-expanded="false">展开全部依据</button></nav>',
        overview(r, profiles, accepted, records, top_three(r["intro"], r["body"], accepted)),
        intro_section(r["intro"], profiles, accepted), body_section(r["body"], records),
        '<details class="audit" id="audit"><summary>技术审计与回执</summary>', audit(r), "</details></main>",
        standards(profiles, accepted), '<script type="text/javascript">',
        (ASSETS / "report.js").read_text(encoding="utf-8"), "</script></body></html>\n",
    ])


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
