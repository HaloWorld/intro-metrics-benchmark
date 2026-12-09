"""Render the same validated three sections as Markdown and self-contained HTML."""

import html
import json
import re
from pathlib import Path

from scripts.reviewer_criteria.files import write_bytes
from .model import AXES, INTRO, LEVELS, validate

CHECK_LABEL = {
    "screened": "已对输入文字做规则筛查",
    "archive_verified": "已核对归档门禁与来源",
    "blocked": "未通过",
    "not_requested": "本次未检查",
}
STAGE = {"v1": "编号 V1", "claims": "引言立靶", "risks": "正文四项"}
ORIGIN = {
    "archive": "历史回执",
    "batch": "本次提交",
    "cache": "本地缓存",
    "resumed": "续接已有请求",
    "not_submitted": "未提交评分请求",
    "unconfirmed_submission": "首次提交时间待核",
}


def content(r):
    a, b, q = r["intro"], r["body"], r["quality"]
    sections = [
        ("intro", "引言四项诊断", []),
        ("body", "正文四大风险自查清单", []),
        ("quality", "自动质检摘要", []),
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
        rows.append(("p", "引言分暂缺。" + a["reason"]))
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
        rows.append(("p", b["reason"]))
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
    for _, title, rows in content(r):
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
    return "\n".join(out)


CSS = """html{color-scheme:light}body{max-width:51rem;margin:2.5rem auto;padding:0 1.3rem;color:#172c32;background:#fff;font:16px/1.65 system-ui,sans-serif;overflow-wrap:anywhere}h1,h2,h3{line-height:1.35}h2{margin-top:2.3rem;border-bottom:1px solid #bdcaca;padding-bottom:.45rem}h3{margin-top:1.6rem}nav{display:flex;gap:1.2rem;flex-wrap:wrap}a,summary{color:#155752}summary{cursor:pointer}blockquote{margin:.45rem 0;padding:.4rem .85rem;border-left:3px solid #b5c7c3;white-space:pre-wrap}small{color:#435a5c}details{margin:.65rem 0}strong{font-weight:650}@media print{nav{display:none}details>blockquote{display:block}}"""


def html_report(r):
    validate(r)
    esc = html.escape
    sections = content(r)
    out = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>作者改稿报告</title><style>'
        + CSS
        + "</style><main>",
        "<h1>作者改稿报告</h1><p>稿件 "
        + esc(r["source_id"])
        + '</p><nav aria-label="报告目录">'
        + "".join(f'<a href="#{k}">{s}</a>' for k, s, _ in sections)
        + "</nav>",
    ]
    for k, s, rows in sections:
        out.append(f'<section id="{k}"><h2>{s}</h2>')
        for kind, value in rows:
            if kind == "refs":
                out.append(f"<details><summary>查看 {len(value)} 处原文引用</summary>")
                for c in value:
                    out.append(
                        "<blockquote><small>"
                        + esc(where(c))
                        + "</small><br>"
                        + esc(c["quote"])
                        + "</blockquote>"
                    )
                out.append("</details>")
            else:
                tag = {"h": "h3", "p": "p", "level": "strong"}[kind]
                out.append(f"<{tag}>{esc(value)}</{tag}>")
        out.append("</section>")
    return "\n".join(out + ["</main></html>", ""])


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
