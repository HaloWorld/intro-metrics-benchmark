"""Build a fully offline Chinese report from the delivered machine-readable records."""
from html import escape
import json
from collections import Counter
from pathlib import Path

R=Path(__file__).resolve().parents[2]/'reports/introir_vs_llm'
NAMES={'A':'现有融合','B':'直接读稿','C':'读稿加 IR','IR':'纯 IR 定位'}
LABELS={'supported':'原表述成立','qualified':'需要限定','conflict':'证据冲突','insufficient':'材料不足'}
QS={'effective':'正确且实质','wrong':'错误','trivial':'正确但琐碎','unsubstantiated':'证据不足','abstain':'弃权','unavailable':'未取得输出','unreviewed':'裁决待核'}
QSHORT={'effective':'有效','wrong':'错误','trivial':'琐碎','unsubstantiated':'证据不足','abstain':'弃权','unavailable':'未运行','unreviewed':'待核'}
def get(file):
    return json.loads((R/file).read_text())
def h(v):
    return escape(str(v),quote=True)
def num(v):
    return f'{v:.1f}'.removesuffix('.0')
def pct(v):
    return '—' if v is None else num(v*100)+'%'
def pp(v):
    return '—' if v is None else (('+' if v>0 else '−' if v<0 else '')+num(abs(v)*100))
def showrate(r):
    return '不适用' if not r or not r['n'] else f"{r['h']}/{r['n']}（{pct(r['p'])}）"
def iid(v):
    return f"[{pp(v[0])}，{pp(v[1])}]" if v is not None else '无法估计'
def compare(v):
    return f"{pp(v['delta'])} 个百分点，95% 区间 {iid(v['ci'])}" if v['n'] else '没有可配对的输出'
def conclusion(v,pos,neg):
    if not v['n']:
        return '缺少配对结果'
    if v['ci'][0]<=0<=v['ci'][1]:
        return '本轮分不出'
    return (pos if v['delta']>0 else neg)+'更好'
def m(a):
    return f'<span class="method" style="--color:var(--{a})">{NAMES[a]}</span>'
def badge(q):
    return f'<span class="q q-{q}">{QSHORT.get(q,q)}</span>'
def table(headers,rows,cls=''):
    return '<div class="scroll"><table class="'+cls+'"><thead><tr>'+''.join('<th>'+x+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+t+'</td>' for t in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def ep(ev,key):
    if not ev:
        return '未提供可定位的正文证据。'
    out=[]
    for x in ev:
        page=x['page']
        out.append(f'<span lang="en">{h(x["quote"])}</span>　<a href="../../local/seed120/pdfs/{h(key)}.pdf#page={page}">PDF 第 {page} 页</a>')
    return '<br>'.join(out)

def endpoints(s):
    block=[]
    for task,title in [('free','自由审查给出有效意见'),('fixed','固定主张判对且证据合格')]:
        rows=[]
        for arm in ('A','B','C','IR'):
            rate=None
            if arm in ('A','B','C') and task=='free':
                rate=s['free'][arm]['available_rate']
            if arm in ('B','C') and task=='fixed':
                rate=s['fixed'][arm]['correct']
            if not rate or not rate['n']:
                why='只有定位' if arm=='IR' else '原生无四分类' if task=='fixed' else '本批无模型输出'
                rows.append(f'<div class="metric"><div class="metric-line">{m(arm)}<span class="muted">{why} · 不适用</span></div></div>')
                continue
            lo,hi=rate['ci']
            rows.append(f"""<div class="metric" style="--color:var(--{arm})"><div class="metric-line">{m(arm)}<span>{showrate(rate)}　[{pct(lo)}, {pct(hi)}]</span></div>
            <div class="scale"><span class="whisker" style="left:{100*lo}%;width:{100*(hi-lo)}%"></span><span class="point" style="left:{rate['p']*100}%"></span></div></div>""")
        block.append(f'<div><h3>{title}</h3>'+''.join(rows)+'<div class="axis"><span>0%</span><span>50%</span><span>100%</span></div></div>')
    b=s['free']['B']['available_rate'];c=s['free']['C']['available_rate']
    return f"""<figure><h3 class="figuretitle">直接读稿交付 {b['h']} 条有效意见，加 IR 后为 {c['h']} 条</h3><p class="note">本批 {s['n']} 篇。点为比例，横线为 Wilson 95% 区间。四分类要求类别与参考一致，且裁决确认答复证据成立。</p><div class="twoup">{''.join(block)}</div></figure>"""

def flips(s,primary=False):
    pieces=[]
    for key,title in [('fixed_BC','固定主张'),('free_BC','自由审查')]:
        v=s['paired'][key];(neither,w),(l,both)=v['table']
        cells=[(w,'winc','加 IR 独对'),(l,'winb','直接读稿独对'),(both,'both','两组都对'),(neither,'neither','两组都未判对')]
        strip=''.join(f'<span class="{cl}" style="width:{100*k/max(v["n"],1)}%" title="{label} {k} 篇">{k}</span>' for k,cl,label in cells if k)
        legend=''.join(f'<span><i class="dot {cl}"></i>{label} {k}</span>' for k,cl,label in cells)
        pieces.append(f'<div class="fliprow"><b>{title} · {v["n"]} 篇</b><div><div class="strip">{strip}</div><div class="legend">{legend}</div></div></div>')
    f=s['paired']['fixed_BC'];w,l=f['table'][0][1],f['table'][1][0]
    return f"""<figure class="hero-figure"><h2>同一句主张，加 IR 后改对 {w} 篇，也改错 {l} 篇</h2>{''.join(pieces)}<figcaption>每篇一条固定主张。自由审查的“对”指交付正确且有实质意义的意见，未交付有效意见也计入该项翻转。固定主张净差为 {compare(f)}。</figcaption></figure>"""

def flip_details(rows):
    entries=[]
    by_reason=Counter()
    for r in rows:
        b,c=(r['fixed'][a] for a in ('B','C'))
        if not b or not c or b['correct'] is None or c['correct'] is None or b['correct']==c['correct']:
            continue
        direction='改对' if c['correct'] else '改错'
        cause='类别改变' if b['exact']!=c['exact'] else '类别均对，证据合格性改变'
        by_reason[direction,cause]+=1
        loser=b if c['correct'] else c
        k=r['id']
        entries.append([f'<a href="#paper-{k}">{k}</a>',direction, LABELS[r['reference']['label']],
            LABELS[b['answer']['label']],LABELS[c['answer']['label']],
            h(cause)+'。'+h(loser['judge_reason'])])
    lines='；'.join(f'{k[0]}中有 {n} 篇为{k[1]}' for k,n in sorted(by_reason.items()))
    text=(f'<p>{h(lines)}。</p>' if lines else '<p>本批没有出现固定题翻转。</p>')
    if entries:
        text+=table(['论文','加 IR 后','参考','直接读稿','加 IR','失分原因'],entries,'audit-table')
    free=[]
    for r in rows:
        b,c=(r['free'][a] for a in ('B','C'))
        if b['quality'] in ('unavailable','unreviewed') or c['quality'] in ('unavailable','unreviewed'):
            continue
        if (b['quality']=='effective')==(c['quality']=='effective'):
            continue
        k=r['id']
        free.append([f'<a href="#paper-{k}">{k}</a>',badge(b['quality']),badge(c['quality']),
                    h((c if c['quality']=='effective' else b).get('judge_reason',''))])
    return '<details><summary>逐条查看加 IR 改对、改错了什么</summary>'+text+('<h4>自由意见交付发生翻转</h4>'+table(['论文','直读','加 IR','有效意见的依据'],free,'audit-table') if free else '')+'</details>'

def confusion(s):
    boxes=[]
    for arm,rgb in [('B','41,94,145'),('C','20,118,101')]:
        mat=s['fixed'][arm]['confusion']
        rows=[]
        for i,(label,row) in enumerate(zip(LABELS.values(),mat,strict=True)):
            total=sum(row)
            cells=[]
            for j,k in enumerate(row):
                shade=.05+.22*k/max(1,total)
                cells.append(f'<td class="heat {"diag" if i==j else ""}" style="--rgb:{rgb};--a:{shade:.3f}">{k}</td>')
            rows.append(f'<tr><th class="rowlabel">{label} <small>({total})</small></th>'+''.join(cells)+'</tr>')
        boxes.append(f'<div><h3>{m(arm)}</h3><table class="matrix"><thead><tr><th>参考 ↓ / 输出 →</th>'+''.join('<th>'+w+'</th>' for w in ['成立','限定','冲突','不足'])+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>')
    b,c=[s['fixed'][a]['confusion'] for a in ('B','C')]
    over=lambda mat:mat[0][1]+mat[0][2]
    release=lambda mat:mat[1][0]+mat[2][0]
    return f"""<figure><h3 class="figuretitle">对原本成立的主张，两组分别有 {over(b)} 次和 {over(c)} 次要求限定或判为冲突</h3><p class="note">行是冻结的参考判断，列是模型给出的类别。格中为篇数，括号是该类分母。证据质量另计，矩阵保留原始分类。</p><div class="twoup">{''.join(boxes)}</div><figcaption>对确实需要限定或与证据冲突的主张，直接读稿放行为“成立” {release(b)} 次，加 IR 后 {release(c)} 次。正文难以裁定的案例单列。</figcaption></figure>"""

def minibar(a,r):
    if not r or not r['n']:
        return '不适用'
    return f'<div class="minibar"><span style="width:{100*r["p"]}%;background:var(--{a})"></span></div>'+showrate(r)

def locations_chart(s,old):
    vals=s['location']
    new=table(['方法','首选句值得看 / 已选句','在值得看的句上判断正确 / 已发','其中正确且实质'],[
        [m(a),minibar(a,vals[a]['worth']),minibar(a,vals[a]['after_correct']) if a!='IR' else '不适用',showrate(vals[a]['after']) if a!='IR' else '不适用'] for a in ('A','B','C','IR')])
    oldtxt=table(['历史定位器','正式评语 Hit@1'],[[m(a),f'<div class="minibar"><span style="width:{100*old[k]["hit1"]}%;background:var(--{a})"></span></div>{pct(old[k]["hit1"])} · 39 篇'] for a,k in [('A','Hybrid_clean_rank'),('IR','IR_clean')]])
    b,c=vals['B']['worth'],vals['C']['worth']
    a=vals['A']['worth']; cond=vals['B']['after_correct']; with_ir=vals['C']['after_correct']
    paired=s['paired']['fixed_BC']
    diagnostic=f'在各自选中且值得看的句上，直接读稿有 {showrate(cond)} 判断正确，加 IR 为 {showrate(with_ir)}。换成完全相同的固定主张，两组差为 {compare(paired)}。前一项的入选句会随方法变化，后一项才控制了选句差异。'
    if a['n']:
        diagnostic+=f'现有融合的定位为 {showrate(a)}，定位后的正确判断为 {showrate(vals["A"]["after_correct"])}。'
    return f"""<figure><h3 class="figuretitle">盲核认为直接读稿选中的 {b['h']} 句、加 IR 选中的 {c['h']} 句值得作者回看</h3><div><h4>本批 {s['n']} 篇 · 原稿独立模型复核</h4>{new}</div><div><h4>历史 39 篇 · 正式评语的句子定位</h4>{oldtxt}</div><figcaption>上表先看该句是否存在实质问题或被低估的贡献，再看方法给出的意见。判断正确包括正确但琐碎。下表用原协议的同分期望，仅作定位背景；两批分母各自独立。没有全引言穷尽标注，无法估计召回率。</figcaption><p>{diagnostic}</p></figure>"""

def paper_table(rows):
    tab=[]
    for row in rows:
        key=row['id']
        terms=[]
        for a in ('B','C'):
            v=row['fixed'][a]
            terms.append('—' if not v or v['correct'] is None else ('✓ ' if v['correct'] else '× ')+LABELS[v['answer']['label']])
        tab.append([f'<a class="tbl-id" href="#paper-{key}">{key}</a>',*[badge(row['free'][a]['quality']) for a in ('A','B','C')],*terms])
    n=len(rows)
    divergent=sum(len({r['free'][a]['quality'] for a in ('A','B','C') if r['free'][a]['quality']!='unavailable'})>1 for r in rows)
    return f'<figure><h3 class="figuretitle">{n} 篇中有 {divergent} 篇的自由意见得到不同裁决</h3><p class="note">点击论文编号查看各组原答、引言原句和可打开的正文页。固定题的勾号同时要求类别和证据正确。</p>'+table(['论文','融合 · 自由','直读 · 自由','加 IR · 自由','直读 · 固定','加 IR · 固定'],tab,'audit-table')+'</figure>'

def band_summary(s):
    rows=[]
    for a in ('A','B','C'):
        z=s['free'][a];v=z['counts']
        rows.append([m(a),*[str(v[k]) for k in ('effective','wrong','trivial','unsubstantiated','abstain','unavailable','unreviewed')],showrate(z['precision']),showrate(z['coverage'])])
    t=table(['方法','有效','错误','琐碎','证据不足','弃权','缺调用','待裁决','有效 / 已裁已发','已发 / 可运行'],rows)
    pairs=[]
    for k,name in [('free_AB','直接读稿减现有融合 · 自由'),('free_BC','加 IR 减直接读稿 · 自由'),('fixed_BC','加 IR 减直接读稿 · 固定'),('fixed_label_BC','固定 · 仅比类别'),('fixed_BC_stable_ref','固定 · 首次两次参考一致且无争议')]:
        v=s['paired'][k]
        pairs.append([name,str(v['n']),compare(v),('%.3f'%v['p']) if v['p'] is not None else '—'])
    n=s['native']
    return '<details><summary>分母、遗漏、配对区间与敏感性分析</summary>'+t+table(['同篇配对','篇数','差值及 95% 区间','精确 McNemar p'],pairs)+f'<p>固定题只按类别计，直接读稿 {showrate(s["fixed"]["B"]["exact"])}，加 IR {showrate(s["fixed"]["C"]["exact"])}。现有方法在原生候选中匹配 {n["matched"]} 条，其可判“支持 / 不利”的子集命中 {showrate(n["binary"])}。四分类的总分母为 {s["n"]}。</p><p>第一次参考复读类别不一致 {s["initial_disagreements"]} 篇，终裁仍记录歧义 {s["disputed_references"]} 篇。待裁决的意见不计作错误。多项区间未经多重比较校正。</p></details>'

def case_candidates(rows):
    groups=[
        ('现有方法独赢','free',lambda r:r['free']['A']['quality']=='effective' and all(r['free'][a]['quality'] in ('wrong','trivial','unsubstantiated','abstain') for a in ('B','C'))),
        ('直接读稿独赢','free',lambda r:r['free']['B']['quality']=='effective' and all(r['free'][a]['quality'] in ('wrong','trivial','unsubstantiated','abstain') for a in ('A','C'))),
        ('加 IR 后纠正','fixed',lambda r:r['fixed']['B'] and r['fixed']['C'] and r['fixed']['B']['correct'] is False and r['fixed']['C']['correct'] is True),
        ('加 IR 后判错','fixed',lambda r:r['fixed']['B'] and r['fixed']['C'] and r['fixed']['B']['correct'] is True and r['fixed']['C']['correct'] is False),
        ('自由审查加 IR 后找到有效意见','free',lambda r:r['free']['B']['quality']!='effective' and r['free']['C']['quality']=='effective'),
        ('两组都正确保留原结论','fixed',lambda r:r['reference']['label']=='supported' and all(r['fixed'][a] and r['fixed'][a]['correct'] for a in ('B','C')))]
    taken=set();picked=[];missing=[]
    for label,kind,pred in groups:
        matches=[r for r in rows if pred(r)]
        if not matches:
            missing.append(label)
            continue
        matches=[r for r in matches if r['id'] not in taken]
        if not matches:
            continue
        def priority(r):
            if kind=='fixed':
                evidence=r['reference']['evidence']
                diverse=len({r['fixed'][a]['answer']['label'] for a in ('B','C')})
            else:
                evidence=[e for a in ('A','B','C') for e in r['free'][a].get('judge_evidence',[])];diverse=0
            return (r['group']!='primary',-diverse,r['reference']['contested'],sum(len(e['quote']) for e in evidence),r['id'])
        r=min(matches,key=priority);taken.add(r['id']);picked.append((label,kind,r))
    return picked,missing

def case_html(tag,kind,r):
    key=r['id'];grp='主实验' if r['group']=='primary' else '旧稿回归'
    if kind=='fixed':
        ref=r['reference']
        choices=''.join(f'<p>{m(a)}　{LABELS[r["fixed"][a]["answer"]["label"]]}。{h(r["fixed"][a]["answer"]["reason"])}</p>' for a in ('B','C'))
        native=r['fixed']['A_native']
        atext=('这一篇未取得现有模型输出。' if r['native']['status']!='available' else '原生候选未匹配该固定句。') if not native else '原生判词 '+h(native['native_verdict'])+'。'
        content=f'<blockquote lang="en">{h(ref["quote"])}</blockquote><p>{ep(ref["evidence"][:1],key)}</p><p>{m("A")}　{atext}</p>{choices}<p><b>裁决</b>　{LABELS[ref["label"]]}。{h(ref["reason"])}</p>'
        for a in ('B','C'):
            v=r['fixed'][a]
            if v['exact'] and not v['grounded']:
                content+=f'<p><b>证据失分</b>　{m(a)}　{h(v["judge_reason"])}</p>'
    else:
        win=next((a for a in ('A','B','C') if r['free'][a]['quality']=='effective'),'B')
        v=r['free'][win];quote=v['answer']['quote']
        content=f'<blockquote lang="en">{h(quote)}</blockquote><p>{ep(v["judge_evidence"][:1],key)}</p>'
        for a in ('A','B','C'):
            u=r['free'][a];ans=u.get('answer') or {}
            different=ans.get('quote') and ans['quote']!=quote
            lead=f'<span lang="en">“{h(ans["quote"])}”</span>　' if different else ''
            content+=f'<p>{m(a)}　{badge(u["quality"])}　{lead}{h(ans.get("judgment") or QS[u["quality"]])}</p>'
        content+=f'<p><b>裁决</b>　{h(v["judge_reason"])}</p>'
    return f'<article class="case"><span class="badge">{grp} · {key}</span><h3>{tag}</h3>{content}<a href="#paper-{key}">打开这篇的全部原答与证据</a></article>'

def paper_detail(r):
    k=r['id'];ref=r['reference']
    text=f'<details class="paper" id="paper-{k}"><summary><span class="tbl-id">{k}</span>　{h(r["title"])}</summary><p class="mini">{h(r["area"])} · {r["year"]} · PDF {r["pages"]} 页 · <a href="../../local/seed120/pdfs/{k}.pdf">打开本机原稿</a> · <a href="{h(r["url"])}">登记的原稿来源</a></p>'
    text+='<h4>自由审查</h4>'
    for a in ('A','B','C'):
        v=r['free'][a];ans=v.get('answer') or {}
        text+=f'<p>{m(a)}　{badge(v["quality"])}</p>'
        if ans and ans.get('quote'):
            text+=f'<blockquote lang="en">{h(ans["quote"])}</blockquote><p>{h(ans.get("interpretation",""))} {h(ans.get("judgment",""))} {h(ans.get("importance",""))}</p>'
            text+=f'<p class="note">答复引用　{ep(ans.get("evidence",[]),k)}</p>'
        if v.get('judge_reason'):
            text+=f'<p>盲核　{h(v["judge_reason"])}</p><p class="note">裁决引用　{ep(v["judge_evidence"],k)}</p>'
    text+=f'<h4>固定主张</h4><blockquote lang="en">{h(ref["quote"])}</blockquote><p>冻结参考　<b>{LABELS[ref["label"]]}</b>。{h(ref["reason"])}</p><p class="note">{ep(ref["evidence"],k)}</p>'
    for a in ('B','C'):
        v=r['fixed'][a]
        if v:
            ans=v['answer']
            text+=f'<p>{m(a)}　<b>{LABELS[ans["label"]]}</b>。{h(ans["reason"])}</p><p class="note">答复引用　{ep(ans["evidence"],k)}</p><p>证据复核　{h(v["judge_reason"])}</p>'
    t=r['selection'].get('IR')
    if t:
        text+=f'<h4>纯 IR 首选句</h4><blockquote>{h(t["quote"])}</blockquote><p>定位盲核　{h(t["reason"])}</p>'
    return text+'</details>'

def readings(s):
    ab=s['primary']['paired']['free_AB']
    origin='主实验'
    group='primary'
    if not ab['n']:
        ab=s['regression']['paired']['free_AB'];origin='单列的旧稿回归';group='regression'
    ax=s[group]['free']['A']['available_rate'];bx=s[group]['free']['B']['available_rate']
    first=f'{origin}中，现有融合 {showrate(ax)}，直接读稿 {showrate(bx)}。直接读稿减融合为 {compare(ab)}。'
    if group=='regression':
        first+='40 篇主实验缺少现有快照的新调用，所以这个比较只适用于回归稿。'
    bc=s['primary']['paired']['fixed_BC'];fc=s['primary']['paired']['free_BC']
    second=f'固定题 {compare(bc)}，自由审查 {compare(fc)}。两项差值均为加 IR 减直接读稿。'
    return ab,bc,fc,group,conclusion(ab,'直接读稿','现有融合'),first,conclusion(bc,'读稿加 IR','直接读稿'),second

def main():
    s=get('summary.json');rows=get('papers.json');cohort=get('cohort.json');provenance=get('provenance.json')
    ab,bc,fc,group,ac,aanswer,cc,canswer=readings(s)
    by={g:[r for r in rows if r['group']==g] for g in ('primary','regression')}
    head=f"""<header class="mast"><span class="wordmark">引言审查对照实验</span><nav><a href="#results">结果</a><a href="#cases">分歧案例</a><a href="#allpapers">逐篇证据</a><a href="#methods">复现</a></nav></header><main><div class="intro">
    <h1>读完整篇论文，IntroIR 带来了什么？</h1><p class="sub">40 篇主实验，20 篇旧稿单列回归，覆盖 10 个计算机领域。每篇自由选一句，再独立判断同一条固定主张。</p>
    <div class="answers"><article class="answer"><div class="kicker">现有融合与强模型直接读稿</div><h2>{ac}</h2><p>{aanswer}</p></article>
    <article class="answer"><div class="kicker">同一强模型加上 IntroIR</div><h2>固定主张 · {cc}</h2><p>{canswer}</p></article></div>{flips(s['primary'],True)}</div>"""
    bands='<section id="results"><h2>按同一批论文比较</h2><div class="cohort-choice" aria-label="选择统计样本"><button data-tab="primary" aria-pressed="true">主实验 · 40 篇</button><button data-tab="regression" aria-pressed="false">旧稿回归 · 20 篇</button></div>'
    for g,title in [('primary','主实验'),('regression','旧稿回归')]:
        b=s[g]
        bands+=f'<div class="tab-panel" id="tab-{g}"'+(' hidden' if g=='regression' else '')+f'><h3 class="group-title">{title} · {b["n"]} 篇</h3>'
        bands+=endpoints(b)
        if g=='regression':
            bands+=flips(b)
        bands+=flip_details(by[g])
        bands+=confusion(b)+locations_chart(b,s['historical'])+paper_table(by[g])+band_summary(b)+'</div>'
    bands+='</section>'
    picked,missing=case_candidates(rows)
    cases='<section id="cases"><h2>哪些判断改变了结果</h2><div class="cases">'+''.join(case_html(*c) for c in picked)+'</div>'
    if missing:
        cases+='<p class="note">满足完整裁决条件的案例中，以下类型出现 0 例。'+h('、'.join(missing))+'。</p>'
    cases+='</section>'
    take=''
    if ab['ci'] and ab['ci'][0]>0:
        take='只选一种时，我会把强模型直接读稿作为首选。'
    elif ab['ci'] and ab['ci'][1]<0:
        take='这批稿件支持优先使用现有融合做每篇一条的审查。'
    else:
        take='两种方法谁能交付更多有效意见，本轮分不出。'
    stable=s['primary']['paired']['fixed_BC_stable_ref']
    w,l=bc['table'][0][1],bc['table'][1][0]
    fwin,floss=fc['table'][0][1],fc['table'][1][0]
    used=[r for r in get('calls.json') if r['call'] in ('C-fixed-decision','C-free-decision') and r['status']=='completed' and r['paper'] in cohort['primary']]
    irrows=[]
    for kind,caption in [('free','自由审查'),('fixed','固定主张')]:
        for suffix,label in [('_queried','主动调取指定句的结构记录'),('_no_query','仅有默认结构摘要')]:
            v=s['primary']['ir_use'][kind+suffix]
            irrows.append([caption,label,str(v['n']),str(v['table'][0][1]),str(v['table'][1][0])])
    irtable=table(['主实验任务','C 的实际读取','篇数','C 独对','B 独对'],irrows)
    takeaways=f"""<section class="takeaways"><h2>如何选用</h2>
    <p><b>当前选择。</b>{take}{aanswer} 按每篇实际交付的有效意见选方法时，应同时看覆盖率和误判数。</p>
    <p><b>IntroIR 的收益。</b>在 40 篇主实验中，固定主张有 {w} 篇从错到对、{l} 篇从对到错；自由意见有 {fwin} 篇变为有效、{floss} 篇失去有效意见。固定题结论为“{cc}”。这项对照一次加入了结构、实体、句法图和既有因子，无法把净变化分摊给某个单一信号；每组每题只抽样一次，单篇变化也包含生成波动。</p><details><summary>结构信息的实际调用与胜负</summary>{irtable}<p>默认摘要含原句、段落、原生八因子、数量、缩写与交叉引用。额外调用按句返回句法、实体和图边。是否查询由模型自行选择，这些分组仅供解释。</p></details>
    <p><b>适用范围。</b>结果来自可获得原稿的计算机领域研发样本和这次固定的模型配置，裁决由独立模型会话回到原稿完成。剔除参考初判分歧与终裁歧义后，固定题还有 {stable['n']} 篇，配对差为 {compare(stable)}。主实验的“材料不足”参考只有 1 篇，对这一类的成功率无法作稳定估计。这组数据无法估计作者采纳率、全文缺陷召回率或封存稿件上的表现。</p></section>"""
    area_counts=Counter(r['area'] for r in by['primary'])
    meta=get('protocol.json')
    u=s['usage']
    historical=s['historical']
    disputed=[]
    for g in ('primary','regression'):
        for k in s[g]['uncertain_papers']:
            disputed.append(f'<a href="#paper-{k}">{k}</a>')
    disputes='、'.join(disputed) or '无'
    initial_rows=[]
    for k,v in get('reference_checks.json').items():
        if v['locked']['initially_disagreed'] or v['locked']['contested']:
            initial_rows.append([f'<a href="#paper-{k}">{k}</a>',LABELS[v['proposal']['label']],
               LABELS[v['blind_reference']['label']],LABELS[v['locked']['label']],h(v['locked']['reason'])])
    refdisputes=table(['主张','首次选题','独立复读','锁定参考','为什么如此裁定'],initial_rows)
    methods=f"""<section id="methods"><h2>方法、调用与复现</h2>
    <details><summary>研究对象、分组和历史暴露</summary><p>主分支基线 <code>{cohort['baseline']}</code>，对应已合并 PR #7。方案先登记在 <code>40e97a8</code>，全部题目和参考答案封存于 <code>{provenance["freeze_commit"][:8]}</code>。首次正式参评调用在 {provenance["first_contender_utc"]} 发出。Stage 4 比较的是句子定位，Stage 5 用历史评语拟合得到负权重，Stage 5B 提名正向等权融合用于前瞻验证。该报告的 20/30 衡量首选句是否值得提示，本轮逐条核实方法实际写出的判断。A 按原实现合并八项纯 IR 因子的篇内分数、引言模型风险以及正文模型严重度的历史百分位。冻结的 mini/low 模型先从引言选前五句，与 IR 前五句取并集，再对检索到的正文块做核验。并列沿用原哈希，取融合首选的原生判词，不另写一条代替它。</p>
    <p>B 和 C 均为 <code>gpt-6.2-astra</code>，推理档位 high。每篇每题两次推理，第一步读完整引言与逐页全文，可做笔记、主动查询正文并任选至多四张原件页图；第二步取得页图和搜索结果后作答。C 额外收到原有句子、实体、八项因子和 IR 排序信号，并可按句查询语法、实体与图边。B 和 C 的自由审查与固定题互不共享上下文。客户端仅暴露模型标识和推理档位，两组使用相同的服务默认单次输出上限，实际用量另行记录。</p>
    <p>对照共 60 篇，每篇只用一个登记版本。已逐篇核对原件与 IR 登记指纹，其中 38 篇为 PDF 版面路线，22 篇为同版 LaTeX 路线。主实验分层篇数为 {h('，'.join(k+' '+str(v) for k,v in area_counts.items()))}。所有研发论文都经过材料提取和因子运算。“仅因子”指在可查记录中没有针对该文的科学判断回读或已登记的修复。20 篇回归稿全部参加过 Stage 5/5B。本轮仅为现有方法回放这些稿件的真实机器输出，另行盲核其实际意见。强模型没有收到旧判词。仓库盘点列过测试目录中的文件名，600 篇测试稿及 70 篇历史留出稿的原文和答案均未进入本轮。</p><p><a href="cohort.json">全部 120 篇的纳入、排除、既往使用记录与版本指纹</a> · <a href="../../docs/STAGE5B_POSITIVE_AUDIT.md">Stage 5B 原报告</a></p></details>
    <details><summary>盲评、证据和争议</summary><p>先登记样本、方法、并列处理及判分规则，再由只看原稿的会话选出一篇一条的自然主张。另一会话独立判定，分歧回到原页后封存。不含人工改写。正式意见按随机编码打乱，去除臂名与分数，同义同证据判一次，方向相反则分别裁决。主实验发出的 {provenance["primary"]["issued_messages"]} 条意见合并为 {provenance["primary"]["distinct_blind_verdicts"]} 项判词；回归稿对应 {provenance["regression"]["issued_messages"]} 条和 {provenance["regression"]["distinct_blind_verdicts"]} 项。另有一个会话只看原句与论文，独立裁决该句是否值得提示。匿名固定题证据复核不见参考标签。语体和字段丰富度仍可能透露方法线索。</p><p>参考与盲核使用 <code>gpt-6.2-sol / high</code> 的独立会话，两者与参评模型同属一个模型家族。原页引文、物理页码和独立的证据判词都随逐篇数据提供。机器核对引文只能证明来源可追溯，科学解释仍可能有误。</p><p>以下论文曾出现参考类别分歧或盲核标记的争议。{disputes}。</p>{refdisputes}<p><a href="reference_checks.json">有分歧或修订过引文的参考记录</a></p></details>
    <details><summary>运行记录和最短复现命令</summary><p>正式强模型、选题及裁决共 {u['formal']['completed']} 次成功调用，登记尝试 {u['formal']['attempts']} 次，失败 {u['formal']['failed']} 次。排除在统计外的试运行成功 {u['pilot']['completed']} 次，另有 2 次不含论文的连通性检查。正式调用累计输入 {u['formal']['usage'].get('input_tokens',0):,} token，输出 {u['formal']['usage'].get('output_tokens',0):,} token（其中推理 {u['formal']['usage'].get('reasoning_output_tokens',0):,}）。另计现有模型的新 API 请求 {provenance["native"]["new_api_attempts"]} 次。强模型原页附件实发数量为直接读稿 {provenance["formal_reads"]["B"]["source_page_images"]} 页次、加 IR {provenance["formal_reads"]["C"]["source_page_images"]} 页次。这些是客户端记账，未取得按次账单金额。</p>
    <p>从仓库根目录离线重算统计并生成本页：</p><pre>.venv/bin/python -m scripts.introir_study replay
python3 scripts/introir_study/render.py</pre><p>有本地研发原稿、既有 IR/Stage 5 缓存和相应模型权限时，可复跑冻结的采集流程。新调用有采样波动；本轮实际回包逐次缓存。命令和依赖见<a href="reproduce.md">复现说明</a>。</p>
    <p><a href="papers.json">逐篇原答与裁决</a> · <a href="summary.json">统计与配对表</a> · <a href="protocol.json">冻结设计</a> · <a href="references.json">参考主张与证据</a> · <a href="freeze.json">冻结指纹</a> · <a href="calls.json">调用账目</a> · <a href="provenance.json">来源、时序和去重核查</a></p></details></section>"""
    paperlist='<section id="allpapers"><h2>逐篇原答与证据</h2><p class="note">每条引文链接到登记版本的 PDF 物理页。源码仓库没有随附大体积原稿时，可用每篇的来源链接；本页的引句与图表均已内嵌。</p>'
    for g,n in [('primary','主实验'),('regression','旧稿回归')]:
        paperlist+=f'<details class="paper-group"><summary>{n} · {len(by[g])} 篇</summary>'+''.join(paper_detail(r) for r in by[g])+'</details>'
    paperlist+='</section>'
    js="""const tabs=[...document.querySelectorAll('[data-tab]')];for(const b of tabs)b.onclick=()=>{for(const t of tabs){const on=t===b;t.setAttribute('aria-pressed',String(on));document.getElementById('tab-'+t.dataset.tab).hidden=!on;}};
function reveal(){const id=location.hash.slice(1);if(!id.startsWith('paper-'))return;const el=document.getElementById(id);if(!el)return;for(let n=el;n;n=n.parentElement){if(n.tagName==='DETAILS')n.open=true;}requestAnimationFrame(()=>el.scrollIntoView());}window.addEventListener('hashchange',reveal);document.addEventListener('click',e=>{const a=e.target.closest('a');if(a&&a.hash&&a.hash===location.hash)reveal();});reveal();"""
    css=Path(__file__).with_name('report_style.css').read_text()
    content='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>IntroIR 与强模型读稿｜配对实验</title><style>'+css+'</style>'+head+bands+cases+takeaways+methods+paperlist+'<footer>HaloWorld / intro-metrics-benchmark　·　开发语料配对实验</footer></main><script>'+js+'</script></html>'
    (R/'report.html').write_text(content)

if __name__=='__main__':
    main()
