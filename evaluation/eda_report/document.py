"""One content tree drives both complete Markdown and standalone HTML."""

from html import escape as h

from .data import NAME, TIERS, TYPES, CARRIERS


def mdcell(v):
    return str(v).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


class Document:
    def __init__(self, figs):
        self.figs = figs
        self.blocks = []
        self.nav = []
        self.section("overview", "研究结论")

    def section(self, key, title):
        self.nav.append((key, title))
        self.blocks.append(("section", key, title))

    def sub(self, t):
        self.blocks.append(("sub", t))

    def p(self, t):
        self.blocks.append(("p", t))

    def fig(self, key):
        self.blocks.append(("fig", key))

    def table(self, head, rows, caption="", fold=False):
        self.blocks.append(("table", head, list(rows), caption, fold))

    def paper_index(self, ps):
        self.blocks.append(("index", ps))

    def render(self, out):
        title = "引言评分能支持怎样的投稿判断？"
        md = ["# " + title, "", "V1 重测与 V2 清单的离线探索性分析 · 2026 年 12 月 10 日", ""]
        html = []
        for kind, *args in self.blocks:
            if kind == "section":
                k, t = args
                md += ["## " + t, ""]
                html.append(f'<h2 id="{k}">{h(t)}</h2>')
            elif kind == "sub":
                t = args[0]
                md += ["### " + t, ""]
                html.append(f"<h3>{h(t)}</h3>")
            elif kind == "p":
                t = args[0]
                md += [t, ""]
                html.append(f"<p>{h(t)}</p>")
            elif kind == "fig":
                k = args[0]
                t = self.figs[k]
                md += [f"![{t}](figures/{k}.svg)", ""]
                svg = (out / "figures" / (k + ".svg")).read_text()
                html.append(
                    f'<figure id="fig-{k}"><figcaption>{h(t)} <button type="button" data-zoom="{k}">放大图表</button></figcaption>{svg}</figure>'
                )
            elif kind == "table":
                head, rows, caption, fold = args
                if caption:
                    md += [f"**{caption}**", ""]
                md += [
                    "| " + " | ".join(map(mdcell, head)) + " |",
                    "| " + " | ".join("---" for _ in head) + " |",
                ]
                md += ["| " + " | ".join(map(mdcell, row)) + " |" for row in rows] + [""]
                table = (
                    '<div class="scroll"><table><thead><tr>'
                    + "".join(f"<th>{h(str(x))}</th>" for x in head)
                    + "</tr></thead><tbody>"
                )
                table += (
                    "".join(
                        "<tr>" + "".join(f"<td>{h(str(x))}</td>" for x in row) + "</tr>" for row in rows
                    )
                    + "</tbody></table></div>"
                )
                if fold:
                    html.append(
                        f"<details><summary>{h(caption)}（{len(rows)} 行）</summary>{table}</details>"
                    )
                else:
                    html.append((f"<h4>{h(caption)}</h4>" if caption else "") + table)
            elif kind == "index":
                html.append(index_html(args[0]))
                md += [
                    "交互版附有全部 320 篇的逐篇索引，可按样本、档次、稿型、载体、聚类和盲号筛选。",
                    "",
                ]
        nav = "".join(f'<a href="#{k}">{h(t)}</a>' for k, t in self.nav)
        # Full content, SVG, fonts via system fallbacks, and controls all work under file://.
        page = (
            """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src 'none'; connect-src 'none';">
<title>引言评分与投稿判断 · 本地实测报告</title><style>"""
            + CSS
            + """</style></head><body>
<header><div><p>引言评分研究　／　2026 年 12 月 10 日</p><h1>"""
            + title
            + """</h1><p>V1 四维重测与 V2 十六项清单的探索性分析</p></div></header>
<div class="layout"><aside><nav aria-label="报告目录">"""
            + nav
            + """</nav></aside><main>"""
            + "".join(html)
            + """</main></div>
<dialog id="zoom"><div class="toolbar"><strong id="zoomtitle"></strong><label>比例 <select id="scale"><option value="1">100%</option><option value="1.5">150%</option><option value="2">200%</option></select></label><button id="closezoom">关闭</button></div><div id="viewport"><div id="canvas"></div></div></dialog>
<script>"""
            + JS
            + """</script></body></html>"""
        )
        (out / "report.md").write_text("\n".join(md), encoding="utf-8")
        (out / "report.html").write_text(page, encoding="utf-8")


def index_html(ps):
    cols = [
        ("corpus", "样本", ("screen", "ccf_dev")),
        ("tier", "档次", TIERS),
        ("type", "稿型", TYPES),
        ("carrier", "载体", CARRIERS),
        (
            "cluster",
            "联合簇",
            tuple(str(k) for k in sorted({p.cluster for p in ps if p.cluster})) + ("缺测",),
        ),
    ]
    controls = []
    for key, lab, vals in cols:
        opts = '<option value="">全部</option>' + "".join(
            f'<option value="{h(v)}">{h(NAME.get(v, v))}</option>' for v in vals
        )
        controls.append(f'<label>{lab}<select data-filter="{key}">{opts}</select></label>')
    head = "".join(
        "<th>" + t + "</th>"
        for t in (
            "论文盲号",
            "样本／届次",
            "档次",
            "稿型",
            "载体",
            "有效轮",
            "V1 均分",
            "<2 数",
            "联合簇",
            "人类均分",
        )
    )
    rows = []
    for p in ps:
        cluster = str(p.cluster or "缺测")
        at = {k: (cluster if k == "cluster" else getattr(p, k)) for k, _, _ in cols}
        attrs = " ".join(f'data-{k}="{h(v)}"' for k, v in at.items())
        cells = [
            p.id,
            p.edition,
            NAME[p.tier],
            NAME[p.type],
            NAME[p.carrier],
            f"{len(p.good)}/{len(p.runs)}",
            f"{p.score:.2f}" if p.good else "—",
            p.hard if p.good else "—",
            cluster,
            f"{p.human:.2f}" if p.notes else "—",
        ]
        rows.append(
            f'<tr data-id="{h(p.id)}" {attrs}>'
            + "".join(f"<td>{h(str(c))}</td>" for c in cells)
            + "</tr>"
        )
    return (
        '<div class="filters">'
        + "".join(controls)
        + '<label>论文盲号<input id="search" type="search" placeholder="输入编号或前缀"></label>'
        '<button id="reset">重置</button></div><p id="found" aria-live="polite"></p><p><a href="#fig-3A">在聚类图中查看所选论文</a></p><div class="scroll" id="paperlist">'
        "<table><thead><tr>" + head + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


CSS = """
:root{font-family:system-ui,"PingFang SC","Microsoft YaHei",sans-serif;color:#20353e;background:#f7f8f5;line-height:1.7;font-size:15px}
*{box-sizing:border-box}body{margin:0}header{background:#153e46;color:#fbf8ec;border-bottom:6px solid #c78a4a}header div{max-width:1410px;margin:auto;padding:38px 5vw 34px}header p{margin:3px 0;color:#cde6dc;font-size:15px}
h1{font-family:Georgia,"Songti SC",serif;font-size:clamp(30px,4vw,57px);font-weight:600;line-height:1.23;margin:12px 0 14px}
.layout{max-width:1480px;margin:auto;display:grid;grid-template-columns:160px minmax(0,1fr);gap:38px;padding:20px 3vw 72px}
aside nav{position:sticky;top:18px;display:flex;flex-direction:column;gap:6px;padding-top:14px}nav a{color:#284b50;text-decoration:none;border-left:2px solid #c7d4ca;padding:5px 12px;font-size:14px}nav a:hover,nav a:focus{border-color:#168077;background:#e6efea}
main{min-width:0}h2{font-size:clamp(22px,2.2vw,32px);line-height:1.4;margin:44px 0 16px;padding-top:16px;border-top:2px solid #8aaca4;color:#194c50;scroll-margin-top:12px}main>h2:first-child{margin-top:2px}h3{font-size:21px;margin:29px 0 10px;color:#27474b}h4{font-size:15px;margin:14px 0 3px}p{max-width:88ch;margin:10px 0 15px;overflow-wrap:anywhere}
figure{background:#fff;border:1px solid #cdd9d6;margin:17px 0 23px;border-radius:5px;overflow:hidden}figcaption,.toolbar{background:#e9f1ec;padding:7px 13px;color:#245057;display:flex;align-items:center;justify-content:space-between;gap:10px;font-weight:650;font-size:14px}figure>svg{width:100%;height:auto;display:block}
button,select,input{color:#1c4349;border-radius:4px;border:1px solid #9db5ac;background:white;padding:5px 9px;font:inherit;font-size:13px}button{cursor:pointer}button:hover,button:focus{border-color:#1b7166;background:#f0f7f2}details{margin:11px 0;border:1px solid #cddbd7;background:#fff}summary{padding:8px 12px;color:#205d59;cursor:pointer;font-weight:600}
.scroll{max-width:100%;overflow-x:auto}table{width:100%;border-collapse:collapse;background:#fff;font-size:13px;line-height:1.55;font-variant-numeric:tabular-nums;margin:5px 0 13px}
th,td{padding:7px 9px;text-align:left;border-bottom:1px solid #e1e8e3}th{color:#274e51;background:#e8f1ed;white-space:nowrap}tbody tr:nth-child(even){background:#f6f9f6}td{min-width:40px}table td:first-child{font-weight:500}details td{vertical-align:top}
.filtered-out{display:none}.filters{display:flex;flex-wrap:wrap;align-items:end;gap:10px;padding:14px;background:#e9f1ec}label{display:grid;gap:3px;font-size:13px}#paperlist{max-height:560px}#paperlist th{position:sticky;top:0}#paperlist td{white-space:nowrap}
dialog{padding:0;border:1px solid #64877e;border-radius:6px;width:96vw;max-width:96vw;max-height:95vh}dialog::backdrop{background:#122d35bb}.toolbar{position:sticky;top:0;z-index:1}.toolbar strong{margin-right:auto}.toolbar label{display:flex;align-items:center}#viewport{overflow:auto;max-height:82vh}#canvas svg{display:block;width:100%;height:auto}
@media(max-width:850px){.layout{display:block;padding:10px 3vw}aside nav{position:static;flex-direction:row;flex-wrap:wrap;padding:0;gap:2px}nav a{font-size:12px;padding:3px 7px}header div{padding:22px 4vw}figure button{white-space:nowrap}th,td{padding:5px}#paperlist{max-height:65vh}}
"""
JS = """
const dialog=document.querySelector('#zoom'), canvas=document.querySelector('#canvas'), scale=document.querySelector('#scale');
document.querySelectorAll('[data-zoom]').forEach(btn=>btn.addEventListener('click',()=>{
 const svg=btn.closest('figure').querySelector('svg').cloneNode(true);canvas.replaceChildren(svg);
 document.querySelector('#zoomtitle').textContent=svg.querySelector('title').textContent;
 scale.value='1';canvas.style.width='100%';dialog.showModal();document.querySelector('#viewport').scrollTo(0,0);
}));
scale.addEventListener('change',()=>{canvas.style.width=(100*Number(scale.value))+'%';});
document.querySelector('#closezoom').addEventListener('click',()=>dialog.close());
const filters=[...document.querySelectorAll('[data-filter]')], search=document.querySelector('#search'), rows=[...document.querySelectorAll('#paperlist tbody tr')];
const points=[...document.querySelectorAll('figure g[data-paper]')].filter(g=>g.dataset.paper);
function apply(){let n=0;const chosen=new Set();const q=search.value.trim().toLowerCase();for(const r of rows){
 const keep=r.dataset.id.toLowerCase().includes(q)&&filters.every(f=>!f.value||r.dataset[f.dataset.filter]===f.value);
 r.hidden=!keep;if(keep){n++;chosen.add(r.dataset.id);}}for(const pt of points){pt.classList.toggle('filtered-out', !chosen.has(pt.dataset.paper));}document.querySelector('#found').textContent='符合条件 '+n+' / '+rows.length+' 篇';}
filters.forEach(f=>f.addEventListener('change',apply));search.addEventListener('input',apply);
document.querySelector('#reset').addEventListener('click',()=>{filters.forEach(f=>f.value='');search.value='';apply();});apply();
"""
