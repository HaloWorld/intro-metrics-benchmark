"""Render the same validated three sections as Markdown and self-contained HTML."""

import html
import json
import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import NamedTuple

from . import batch, references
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
    if "引文“" in reason:
        return reason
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


def formatted_reason(reason, *, md=False):
    lines = public_reason(reason).splitlines()
    if md:
        return "  \n".join(md_safe(line) for line in lines)
    return "<br>".join(esc(line) for line in lines)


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


def score_text(value):
    return format(Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP), "f").rstrip("0").rstrip(".")


def aggregation_note(intro):
    agg = intro.get("aggregation")
    if not agg or (agg["valid_runs"] == 0 and "run_issues" not in agg):
        return ""
    if agg["medoid_run"] is None:
        return f"4 轮独立复评（有效 {agg['valid_runs']}/4 轮）。至少 3 轮有效才显示均分。"
    return (f"4 轮独立均分（有效 {agg['valid_runs']}/4 轮）。"
            f"单轮总分范围 {score_text(agg['total_min'])}–{score_text(agg['total_max'])}。"
            f"第 {agg['medoid_run']} 轮最接近四维均值（总分 {score_text(agg['medoid_total'])}），"
            "下方主张、原句和改写建议来自这一代表轮。")


def boundary_note(item):
    if not item.get("boundary_warning"):
        return ""
    scores = " / ".join(score_text(n) if n is not None else "缺测" for n in item["run_scores"])
    return f"边界波动　四轮得分依次为 {scores}。请结合代表轮原句复核该项。"


def medoid_note(item):
    return f"代表轮对应 {score_text(item['medoid_score'])} 分档，本项均分为 {score_text(item['score'])} 分。"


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
            f"{NUMBERS[list(INTRO).index(dim)]} {SHORT_INTRO[dim]} {score_text(intro['items'][dim]['score'])}/4",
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


def score_drawer(cells, index, item):
    score = item.get("medoid_score", item["score"])
    out = ['<details class="drawer grading"><summary>本项 0–4 分判定标准</summary><ul class="rubric">']
    for point, text in grade_rows(cells, index, score):
        hit = ' class="current" aria-current="true"' if score == point else ""
        out.append(f"<li{hit}><b>{point:g} 分</b><span>{esc(text)}</span></li>")
    note = medoid_note(item) + " " if "medoid_score" in item else ""
    out.append(f'</ul><p class="rubric-note">{note}{RUBRIC_NOTE}</p></details>')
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
        desc.append(f"{SHORT_INTRO[dim]}：本稿 {score_text(items[dim]['score'])}，{refs}。")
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
            out.append(f'<text class="point-label" x="{at+8:g}" y="{y+5}">{score_text(score)}</text>')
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


def open_standards(label, style, *, target=None):
    jump = f' data-standards-target="{esc(target)}"' if target else ""
    return f'<button type="button" class="{style}" data-standards{jump} aria-haspopup="dialog" aria-controls="standards">{label}</button>'


def overview(report, profiles, accepted, records, priorities):
    intro, body = report["intro"], report["body"]
    counts = Counter(f["level"] for _, _, f in records)
    out = ['<section class="hero" id="overview" aria-label="本稿总览"><div class="hero-grid"><div class="hero-score">']
    if intro["status"] == "ready":
        out.extend([
            f'<div class="score-head"><span class="score">{score_text(intro["total"])} <small>/ 16</small></span><span class="muted">引言总分</span></div>',
            f'<p class="standing">{standing_text(intro, accepted)}</p><p class="standing-note">{STANDING_NOTE}</p>',
            dot_plot(intro["items"], profiles),
        ])
    else:
        out.append(f'<h2>引言评分暂缺</h2><p class="no-data">{formatted_reason(intro["reason"])}</p>')
    if note := aggregation_note(intro):
        out.append(f'<p class="aggregation-note">{esc(note)}</p>')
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
        fill = f' style="--fill:{100 * (score - n):.2f}%"' if state == "half" else ""
        cells.append(f'<i class="{state}"{fill}></i>')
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
            f'<div class="score-row"><div><span class="grade">{score_text(score)} <small>/ 4</small></span>{score_units(score)}</div>',
            dot_plot(intro["items"], profiles, dimension=dim),
            f'</div><p class="delta">{delta_text(margins[dim])}</p>',
            f'<p><span class="label">主要保留</span>{esc(item["reservation"])}</p>',
            f'<p class="action"><span class="label">改写建议</span>{esc(item["revision"])}</p>',
        ])
        if note := boundary_note(item):
            out.append(f'<p class="boundary-warning">{esc(note)}</p>')
        if dim == "mechanism" and intro["mechanism_tip"]:
            out.append(f'<p class="tip">{esc(intro["mechanism_tip"])}</p>')
        out.extend([score_drawer(cells, i, item), quote_drawer(item["citations"]), "</article>"])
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
        open_standards("为什么正文风险不扣总分？", "quiet", target="why-body-unscored"), "</div>",
    ]
    if body["status"] != "ready":
        return "".join(out) + f'<p class="no-data">{formatted_reason(body["reason"])}</p></section>'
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
            STAGE[receipt["stage"]] + (f" 第 {receipt['replicate']} 轮" if "replicate" in receipt else ""),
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
    agg = report["intro"].get("aggregation", {})
    if "citation_checks" in agg:
        paragraph("引言统计四轮实际核验的选句，含未出分轮次。正文另计承诺及最终正文引文。报告展示代表轮的引言原句。")
        for r, checks in enumerate(agg["citation_checks"], 1):
            issue = agg.get("run_issues", [None] * 4)[r - 1]
            paragraph(f"引言第 {r} 轮　引文通过 {checks['verified']} 次，失败 {checks['failed']} 次。" + (f"本轮缺测。{issue}" if issue else ""))
    paragraph("各行列出原回执的用量和费用。合计只计入本次新增。")
    out.append(table(
        ("阶段", "来源", "模型", "输入 tokens", "输出 tokens", "费用"),
        receipt_rows(quality["billing"]), md=md, fees=True,
    ))
    return "\n\n".join(out) if md else "".join(out)


CHART_TITLES = {
    "匿名顶会录拒排对率": "四种评分方法把录用稿排在前面的比例",
    "引文证据独立复核支持率": "抽查中，所引原句能支撑判断的比例",
}
CHART_LABELS = {
    "outcomes": {
        "引言四项": "引言四项（本报告）",
        "全文直读": "直接读全文打分",
        "引言直读": "直接读引言打分",
        "旧正文扣分（已弃用）": "正文风险加总（旧版）",
    },
    "quote_support": {
        "引言分项原句": "引言单项评分",
        "正文核查引用": "正文风险判断",
        "直接读引言（黑盒）": "直接读引言给总分",
    },
}


def bar_chart(title, rows, random=False, *, note="", active_rows=(0,)):
    out = [f'<figure class="evidence-chart"><figcaption>{esc(title)}</figcaption><div class="bars">']
    marker = '<line x1="50%" x2="50%" y1="0" y2="100%" class="chance-line"/>' if random else ""
    for index, (label, value) in enumerate(rows):
        row_class = "bar-row active" if index in active_rows else "bar-row"
        out.append(
            f'<div class="{row_class}"><span class="bar-label">{esc(label)}</span>'
            '<svg class="bar-track" aria-hidden="true" focusable="false">'
            '<rect class="bar-bg" y="32%" width="100%" height="36%" rx="3"/>'
            f'<rect class="bar-fill" y="32%" width="{value:g}%" height="36%" rx="3"/>{marker}</svg>'
            f'<span class="bar-value">{value:.1f}%</span></div>'
        )
    if random:
        out.append('<div class="bar-row"><span class="chance-label">50% 随机</span></div>')
    out.append("</div>")
    if note:
        out.append(f'<p class="figure-note">{esc(note)}</p>')
    return "".join(out) + "</figure>"


def outcome_notes(note, rates):
    # V1 stores the common cohort and the alternative body score in the caption.
    match = re.fullmatch(
        r"(\d+) 篇共同有效历史稿；(\d+) 对同届录用和拒稿稿件，同分计半。"
        r"([\d.]+)% 对应四项正文核查加总。另一种正文综合打分为 ([\d.]+)%。", note
    )
    if not match:
        return note, ""
    papers, pairs, old, other = match.groups()
    old_rate = rates.get("旧正文扣分（已弃用）", float(old))
    lower = "，两者均低于引言四项" if rates.get("引言四项", 0) > max(old_rate, float(other)) else ""
    return (
        f"四种方法均有有效评分的历史匿名稿共 {papers} 篇，组成 {pairs} 对同届录用稿与拒稿。",
        f"已弃用的四项正文风险加总法排对 {old_rate:.1f}%，另一种正文综合评分排对 {other}%{lower}。",
    )


def quote_note(note):
    match = re.fullmatch(
        r"独立模型请求复核。引言分项 (\d+/\d+)，正文核查 (\d+/\d+)，直接读引言 (\d+/\d+)。"
        r"抽查对象和分母不同，支持率衡量引用能否支撑该次判断。", note
    )
    if not match:
        return note
    intro, body, direct = match.groups()
    return (f"按「获原句支持的条数 / 抽查条数」计，引言单项评分 {intro}，正文风险判断 {body}，"
            f"直接读引言给总分 {direct}。三组抽查对象和分母不同。")


CCF_GROUPS = ("A", "B", "C", "outside")


def ccf_years(profile):
    if profile["id"] in CCF_GROUPS:
        match = re.fullmatch(r"(\d{4}–\d{4}) 年开发集已发表论文引言；本档送评 \d+ 篇，有效 (\d+) 篇。", profile["source_note"])
        if match and int(match[2]) == profile["n"]:
            return match[1]
    return None


def profile_source(profile):
    note = profile["source_note"]
    group = {"accepted": "录用稿", "rejected": "拒稿"}.get(profile["id"])
    if group and note == f"ICLR、NeurIPS 历史匿名初稿；筛查与独立复核中具有有效引言四项分的{group}。":
        return "ICLR、NeurIPS 往届匿名初稿（两批历史盲测合并样本）。"
    years = ccf_years(profile)
    return f"{years} 年已发表论文的引言。" if years else note


def reference_trends(profiles):
    groups = {p["id"]: p for p in profiles}
    result = ""
    if "accepted" in groups and "rejected" in groups:
        accepted, rejected = groups["accepted"], groups["rejected"]
        a, r = round(accepted["total_mean"], 2), round(rejected["total_mean"], 2)
        if accepted["model"] == rejected["model"] and a > r:
            result = f"同一模型评分时，顶会录用稿的均值为 {a:.2f} 分，高于拒稿的 {r:.2f} 分。"
        else:
            result = f"顶会录用稿和拒稿的均值分别为 {a:.2f} 分和 {r:.2f} 分。"
    if not all(key in groups for key in CCF_GROUPS):
        return result
    cohorts = [groups[key] for key in CCF_GROUPS]
    if len({p["model"] for p in cohorts}) != 1:
        return result + "发表场所各档使用的模型不同，比较均值时请对照模型列。"
    years = {ccf_years(p) for p in cohorts}
    period = f"{next(iter(years))} 年" if len(years) == 1 and None not in years else ""
    means = [round(p["total_mean"], 2) for p in cohorts]
    descending = all(left > right for left, right in zip(means, means[1:]))
    trend = "均值逐档降低" if descending else "各档均值如下"
    values = " → ".join(f"{p['label']} {p['total_mean']:.2f}" for p in cohorts)
    return result + f"{period}已发表论文按场所分档后，{trend}（{values}）。"


def ccf_sampling():
    data = json.loads(references.PROFILE_PATH.read_bytes())
    groups = data.get("dev_measurement", {}).get("by_group", {})
    sizes = {sum(groups[key].values()) for key in CCF_GROUPS if key in groups}
    invited = f"每档送评 {next(iter(sizes))} 篇。" if len(sizes) == 1 and all(k in groups for k in CCF_GROUPS) else ""
    return (
        f"{invited}被模型认出、文本异常或引文未过核验的稿件不计入均值。"
        "各档样本较小且跨学科，差异受抽样影响，只作大致参照。"
    )


def reference_table(profiles, *, md):
    shared_model = len({p["model"] for p in profiles}) == 1
    headers = ["参考组", "有效篇数", "总分均值"]
    if not shared_model:
        headers.append("模型")
    headers.append("样本来源")
    rows = []
    for p in profiles:
        label = {"顶会录用均值": "顶会录用稿", "顶会拒稿均值": "顶会拒稿"}.get(p["label"], p["label"])
        row = [label, str(p["n"]), f'{p["total_mean"]:.2f}']
        if not shared_model:
            row.append(p["model"])
        rows.append([*row, profile_source(p)])
    if not shared_model:
        model_note = "各组按同一量表评分，所用模型见表。"
    elif profiles[0]["model"] == batch.MODEL:
        model_note = "各组均使用上述引言评分模型和量表。"
    else:
        model_note = f"各组均由 {profiles[0]['model']} 按同一量表评分。"
    return model_note, table(headers, rows, md=md)


def standards(profiles, accepted, *, md=False):
    evidence = json.loads((STANDARD / "validation.json").read_bytes())
    outcomes = evidence["outcomes"]
    rates = dict(outcomes["series"])
    intro_rate = rates.get("引言四项")
    cohort_note, body_rates = outcome_notes(outcomes["note"], rates)
    cutoff = next(
        i / 2
        for i in range(len(accepted["total_histogram"]))
        if sum(accepted["total_histogram"][: i + 1]) >= 0.9 * accepted["n"]
    )
    below, tied, n = standing(cutoff, accepted)

    def heading(text, level=3, *, anchor=None):
        if md:
            return "#" * level + " " + md_safe(text)
        target = f' id="{esc(anchor)}" tabindex="-1"' if anchor else ""
        return f"<h{level}{target}>{esc(text)}</h{level}>"

    def paragraph(text, label=None):
        content = md_safe(text) if md else esc(text)
        if label:
            bold = f"**{md_safe(label)}**" if md else f"<strong>{esc(label)}</strong>"
            content = bold + "　" + content
        return content if md else f"<p>{content}</p>"

    def points(entries, *, ordered=False, style=None):
        items = [paragraph(text, label) for label, text in entries]
        if md:
            return "\n".join((f"{i}. " if ordered else "- ") + item for i, item in enumerate(items, 1))
        tag = "ol" if ordered else "ul"
        attr = f' class="{style}"' if style else ""
        return f"<{tag}{attr}>" + "".join(f"<li>{item}</li>" for item in items) + f"</{tag}>"

    def chart(key, current_methods, note):
        data = evidence[key]
        title = CHART_TITLES.get(data["title"], data["title"])
        labels = CHART_LABELS[key]
        series = data["series"]
        rows = [(labels.get(label, label), value) for label, value in series]
        random = key == "outcomes"
        if md:
            numbers = [(label, f"{v:.1f}%") for label, v in rows]
            if random:
                numbers.append(("随机猜测", "50%"))
            headers = ("评分方法", "排对比例") if random else ("判断来源", "获原句支持的比例")
            return f"**{md_safe(title)}**\n\n{table(headers, numbers, md=True)}\n\n{md_safe(note)}"
        methods = [label for label, _ in series]
        active_rows = (0,)
        if sorted(methods) == sorted(labels):
            active_rows = [i for i, method in enumerate(methods) if method in current_methods]
        return bar_chart(title, rows, random, note=note, active_rows=active_rows)

    model_note, profile_table = reference_table(profiles, md=md)

    comparison = f"引言四项在录用与拒稿配对中排对 {intro_rate:.1f}%。" if intro_rate is not None else ""
    rank_lead = f"仅凭引言四项就排对 {intro_rate:.1f}%" if intro_rate is not None else None
    ranking = "往届 ICLR、NeurIPS 的匿名初稿按同届配对，每对一篇录用稿和一篇拒稿。" if rank_lead else "每对含同届的一篇录用稿和一篇拒稿。"
    if "全文直读" in rates and "引言直读" in rates:
        full, intro = rates["全文直读"], rates["引言直读"]
        lower = "，均低于引言四项" if intro_rate is not None and max(full, intro) < intro_rate else ""
        ranking += f"同一模型直接读全文排对 {full:.1f}%，直接读引言排对 {intro:.1f}%{lower}。"

    support = dict(evidence["quote_support"]["series"])
    structured = ("引言分项原句", "正文核查引用")
    support_result = ""
    if all(label in support for label in (*structured, "直接读引言（黑盒）")):
        support_result = (f"所引原句支持了 {support[structured[0]]:.1f}% 的引言单项评分和 {support[structured[1]]:.1f}% 的正文风险判断。"
                          f"直接读引言给总分的一组为 {support['直接读引言（黑盒）']:.1f}%。")
    if all(label in support and round((100 - support[label]) / 10) == 1 for label in structured):
        support_result += "引言评分和正文核查中，仍有约一成判断的推理可能偏牵强。"

    reference_notes = [
        ("首屏“高于 XX%”与前 10% 门槛", "历史参考组单轮总分每 0.5 分一档，首屏按本稿实际总分统计严格低于它的录用稿，同分另列。"
         f"第 90 百分位 {cutoff:g}/16 就是前 10% 的分数门槛。{n} 篇中有 {below} 篇严格低于它，"
         f"另有 {tied} 篇同分，因此拿到 {cutoff:g} 分显示“高于 {100 * below / n:.1f}%”。"),
    ]
    if any(p["id"] in CCF_GROUPS for p in profiles):
        reference_notes.append(("CCF 各档样本量", ccf_sampling()))

    title = "公开评分标准与实证依据"
    out = [
        f'<details><summary>{title}</summary>' if md else (
            f'<dialog id="standards" aria-labelledby="standards-title"><div class="modal-head"><h2 id="standards-title">{title}</h2>'
            '<button type="button" class="modal-close" data-close autofocus aria-label="关闭评分标准">关闭</button></div><div class="modal-body">'
        ),
        heading("一、我们测什么"),
        paragraph("本报告不评文采、排版或修辞包装，只看引言的主张和正文兑现承诺的证据。"),
        paragraph("只凭引言原句，看同一条核心主张能否经得起推敲。", "引言四项打分（0–16 分）"),
        points([
            ("① 前作推进", "比最接近的前作实质多做到了什么？"),
            ("② 作用机制", "为什么这个改动能解决旧限制？"),
            ("③ 证据匹配", "引言给出的结果能支撑主张所说的范围吗？"),
            ("④ 问题分量", "谁被旧限制卡住，解决后能带来多大收益？"),
        ], style="method-dimensions"),
        paragraph("单轮每项 0–4 分，0.5 分一档，四项等权相加，满分 16。2 分是合格的常规推进，3 分要有原句可证的实质亮点，"
                  f"4 分留给罕见的边界突破。四项各得 2 分即 8/16，顶会录用稿均值为 {accepted['total_mean']:.2f}/16。"),
        paragraph("展开每项建议下的「本项 0–4 分判定标准」可对照本稿档位。半分要说清哪里超出低档、离高档还缺哪一环。"),
        paragraph("全文模式对照引言承诺，检查" + "、".join(AXES.values()) + "。每条发现按“"
                  + " / ".join(SHORT_LEVEL[k] for k in URGENCY) + "”分级，并给出核查动作。", "正文四轴核查（4 档风险清单，不扣总分）"),

        heading("二、我们怎么评"),
        points([
            ("去敏、编号，认出即弃权", "默认在本机移除首页署名与单位、致谢和参考文献，遮盖邮箱和项目链接。"
             "只送评去敏后的编号文本（I 为引言，B 为正文）。模型自报认出特定论文时，该轮弃权并标缺测。"),
            ("固定配置，只读引言", f"{batch.MODEL} 使用 medium 推理强度和冻结的 V1 量表，看不到正文。"
             "每轮锁定一条核心主张，先写四项保留意见，再逐项选原句、写理由、定档。自称“首次”或“SOTA”、堆砌跑分都不加分。"
             "v1.2.0 独立评 4 轮，至少 3 轮有效才取均值，否则标记缺测。"
             "代表轮是四维距均值最近的一轮，提供原句与改写建议。某维跨 2 分线或极差 ≥1 分时显示边界提示。旧版报告保留其单轮分数。"),
            ("独立核查正文", "另从引言提取 1–3 条核心承诺，每条绑定原句。正文读者对照承诺逐轴核查，看不到引言分数。"),
            ("程序核验，未通过就标缺测", "每条文字引文须在去敏文本中逐字、唯一定位到编号段落和字符区间。引言整段选句可含脱敏替换符，去掉标记后仍须有正文文字。"
             "引言承诺及正文自由短引（含扩展）须避开脱敏替换符。"
             "半分须另附一句说明。③须标出主张范围的引文，得 2 分及以上还须引结果。程序核查说明格式和引文编号。"
             "模块各自核验，失败就注明缺测原因，不补写。若引言输入未过检查，正文也无法核查。"),
        ], ordered=True, style="method-steps"),

        heading("三、凭什么认为有效"),
        heading("1. 用匿名初稿区分顶会录用与拒稿", 4, anchor="why-body-unscored"),
        paragraph(ranking + "录用稿在前算排对，同分算对一半，随机猜测为 50%。", rank_lead),
        paragraph(body_rates + "可修笔误也不该拉低整稿分数，因此正文只列核查清单，不扣引言总分。"),
        chart("outcomes", ("引言四项",), cohort_note),

        heading("2. 用参考样本检验分数梯度", 4),
        paragraph(reference_trends(profiles) + model_note + "只有四项齐全才计入篇数和均值（满分 16）。"),
        profile_table,
        points(reference_notes),

        heading("3. 独立抽查原句能否支撑判断", 4),
        paragraph("报告所列的文字引文全部经过程序逐字定位。另请一个独立模型抽查「单看所引原句，能否支持这条判断？」"),
        chart("quote_support", structured, quote_note(evidence["quote_support"]["note"])),
        paragraph(support_result + "报告保留全部所引原句，可逐条展开核实。"),

        heading("四、已知边界与使用注意"),
        points([
            ("四轮复评仍须回看原句", "200 篇独立留出初稿上，95% 单篇总分误差半宽从单轮 1.09 分降至四轮 0.47 分，跳分 ≥1 分从 26.2% 降至 1.7%。"
             "约半数稿件至少一维触发边界提示，两组四轮均分的三档硬伤建议仍有 14.2% 翻转，补稿档次须由作者结合原句复核。"),
            ("适用于引言写作结构自查与改稿线索", "留出集同届录拒排对率 64.4%，高于随机。Oral 与 Poster 的排对率为 43.0%，未能区分两档。"
             "与早期人类审稿均分的届内相关为 −0.011。仅凭引言无法核查正文实验强度、推导假设或外部新颖性，也不能预测录用或替代全文评审。"),
            ("不能换算成录用概率，也不擅长细分录用稿内部档次", comparison
             + "换用 gpt-6.2-astra 按同一量表评 ICLR 2026 的 252 篇匿名稿，口头报告（Oral）排在海报（Poster）前面的配对占 60.8%。"
             "两次测试的模型和比较对象不同，群体统计无法换算成单篇稿件的录用概率。"),
            ("评测、资源或理论稿的「② 作用机制」容易偏低", "这几类工作往往不以提出新方法或新模块为主。先看该项具体对哪一点有保留，不必因一项低分担心整篇稿件。"),
            ("正文“高风险”有时会放大可修问题", "符号笔误或表述瑕疵也可能被标为高风险。请回到所引原文，按核查动作判断是否影响核心主张。"),
        ]),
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
        return [*out, "引言分暂缺。" + formatted_reason(intro["reason"], md=True)]
    margins = intro_margins(intro, accepted)
    weakest = min(margins, key=margins.get)
    cells = rubric_cells()
    for i, (dim, name) in enumerate(INTRO.items()):
        item = intro["items"][dim]
        score = item["score"]
        out.extend([
            f'<a id="intro-{dim}"></a>', f"### {NUMBERS[i]} {name}　{score_text(score)} / 4",
            ("**最弱项** · " if dim == weakest else "") + delta_text(margins[dim]),
            "**主要保留**　" + md_safe(item["reservation"]), "**改写建议**　" + md_safe(item["revision"]),
        ])
        if note := boundary_note(item):
            out.append("**" + note + "**")
        if dim == "mechanism" and intro["mechanism_tip"]:
            out.append(md_safe(intro["mechanism_tip"]))
        grade = item.get("medoid_score", score)
        marker = "（代表轮）" if "medoid_score" in item else "（本稿）"
        out.extend([
            "<details><summary>本项 0–4 分判定标准</summary>",
            table(("分档", "标准"), [
                (f"{point:g} 分" + (marker if point == grade else ""), text)
                for point, text in grade_rows(cells, i, grade)
            ], md=True), (medoid_note(item) + " " if "medoid_score" in item else "") + RUBRIC_NOTE, "</details>",
            "<details><summary>查看原文依据</summary>", md_citations(item["citations"]), "</details>",
        ])
    return out


def md_body(body, records):
    if body["status"] == "not_requested":
        return []
    out = ["## 正文风险自查清单"]
    if body["status"] != "ready":
        return [*out, formatted_reason(body["reason"], md=True)]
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
    if note := aggregation_note(intro):
        out.append(note)
    if intro["status"] == "ready":
        out.extend([
            f'**引言总分　{score_text(intro["total"])} / 16**', standing_text(intro, accepted), STANDING_NOTE,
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
                ("本稿", "1", *(score_text(intro['items'][d]['score']) for d in INTRO), score_text(intro['total'])),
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
