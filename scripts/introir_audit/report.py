"""Compose the offline report from committed, independently replayable results."""
from html import escape
from pathlib import Path
from base64 import b64encode
from collections import Counter
import json
R=Path(__file__).resolve().parents[2]/'reports/introir_judge_audit'
def load(n):return json.loads((R/n).read_text())
def e(x):return escape(str(x),quote=True)
def nn(x):return f'{x:.1f}'.removesuffix('.0')
def perc(x):return nn(x*100)+'%'
def pp(x):return ('+' if x>0 else '−' if x<0 else '')+nn(abs(x)*100)
def fr(v):return f'{v["h"]}/{v["n"]}'
def ci(v):return '未估计' if not v else f'{pp(v[0])} 至 {pp(v[1])}'
def pair(v):return '缺少可判定配对' if not v['n'] else f'{pp(v["delta"])} 个百分点（配对 95% 区间 {ci(v["ci"])}）'
def rate(v):return fr(v)+(f'（{perc(v["h"]/v["n"])}，95% 区间 {perc(v["ci"][0])}–{perc(v["ci"][1])}）' if v['n'] and v['ci'] else '')
def table(head,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+v+'</th>' for v in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+v+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def fold(title,body,cl='',anchor=''):
    tag=(' id="'+e(anchor)+'"') if anchor else ''
    return '<details class="'+cl+'"'+tag+'><summary>'+e(title)+'</summary>'+body+'</details>'
def img(name,alt):
    path=R/'figures'/(name+'.svg')
    uri=b64encode(path.read_bytes()).decode('ascii')
    return f'<img class="sci" alt="{e(alt)}" src="data:image/svg+xml;base64,{uri}">'
def linked(k):return f'<a href="#p-{k}">{k}</a>'
def evidence(items,k,limit=2):
    if not items:return '未给出正文引文。'
    return '<br>'.join(f'“{e(x["quote"])}”　<a href="../../local/seed120/pdfs/{k}.pdf#page={x["page"]}">原稿第 {x["page"]} 页</a>' for x in items[:limit])
FL={'correct':'事实正确','wrong':'事实错误','insufficient':'证据不足','unresolved':'待领域裁决','abstain':'弃权'}
SEV={'calibrated':'程度恰当','too_severe':'定性过重','too_lenient':'定性过轻','uncertain':'程度难定','unresolved':'程度待裁','inapplicable':'不适用'}
QL={'effective':'有效','wrong':'错误','trivial':'正确但琐碎','unsubstantiated':'依据不足','abstain':'弃权'}
LAB={'supported':'原表述成立','qualified':'需要限定','conflict':'与证据冲突','insufficient':'材料不足'}
NAME={'A':'现有融合','B':'直接读稿','C':'读稿加 IR'}
def label(a):return f'<b style="color:var(--{a})">{NAME[a]}</b>'
def mark(x):return '命中' if x is True else '未中' if x is False else '待裁'
def cell(v):
    score=v['final'];tone='effective' if score['hit'] else 'wrong' if score['fact']=='wrong' else 'unreviewed' if score['hit'] is None else 'trivial'
    return f'<span class="q q-{tone}">{mark(score["hit"])}</span>　'+FL[score['fact']]
def source_ref(r):
    return ''.join(f'<p><b>要点 {i+1}</b>　{e(x["issue"])}　{e(x["fact"])}</p><p>判反会怎样　{e(x["counterfactual"])}</p><p class="note">{evidence(x["evidence"],r["id"])}</p>' for i,x in enumerate(r['reference']['issues'])) or '<p>原稿评审没有锁定足够可靠的决定性要点。已核实的额外发现仍计分。</p>'
def answer_panel(r,a):
    v=r['methods'][a];x=v['answer'];old=v['old'];f=v['final'];k=r['id']
    out=f'<h4>{label(a)}　{cell(v)}</h4>'
    if x.get('abstain'):return out+'<p>本组弃权。</p>'
    out+=f'<blockquote lang="en">{e(x["quote"])}</blockquote><p>{e(x.get("interpretation",""))} {e(x.get("judgment",""))} {e(x.get("importance",""))}</p><p class="note">意见原引　{evidence(x.get("evidence",[]),k,3)}</p>'
    if old:out+=f'<p><b>旧判词</b>　{QL.get(old.get("quality"),"缺失")}。{e(old.get("judge_reason",""))}</p>'
    else:out+='<p class="note">本轮新作答，没有上轮判词。</p>'
    out+=f'<p><b>新判词</b>　{FL[f["fact"]]}，{SEV[f["severity"]]}。{e(f.get("reason",""))}</p><p><b>编辑后果</b>　{e(f.get("counterfactual",""))}</p><p class="note">{evidence(f.get("evidence",[]),k)}</p><p>预设要点 {mark(f["pre"])}，额外发现 {mark(f["extra"])}。{e(f.get("extra_fact","") if f["extra"] else f.get("match_reason",""))}</p>'
    if f['expert']:out+='<p>本意见有尚待领域判断的字段，详见匿名盲审包。</p>'
    return out
def detail(r):
    k=r['id'];out=f'<details class="paper" id="p-{k}"><summary>{k}　{e(r["title"])}</summary><p>{e(r["area"])}　<a href="../../local/seed120/pdfs/{k}.pdf">本机原稿</a> · <a href="{e(r["url"])}">原稿发布地址</a></p>'
    return out+source_ref(r)+''.join(answer_panel(r,a) for a in sorted(r['methods']))+'</details>'
def diag_card(k,d,natural):
    x=d['audit']['output'];fx=d['fixed'];fre=d['free']
    head='分母找对了，为什么固定题失分？' if k=='B03-2024' else '给出反例之后，为什么固定题只判“需要限定”？'
    body=f'<p><b>固定题原句</b></p><blockquote>{e(d["reference"]["quote"])}</blockquote>'
    for a in 'BC':
        f=fre[a];g=fx[a]
        body+=f'<h4>{label(a)}</h4><blockquote>{e(f["answer"]["quote"])}</blockquote><p>自由原答　{e(f["answer"]["judgment"])}</p><p>旧判词　{QL[f["quality"]]}。{e(f["judge_reason"])}</p><p>固定原答　{LAB[g["answer"]["label"]]}。{e(g["answer"]["reason"])}</p><p>旧固定得分　参考为{LAB[d["reference"]["label"]]}，类别{"对" if g["exact"] else "未对"}，证据复核{"通过" if g["grounded"] else "未通过"}。</p>'
        current=natural['methods'][a]
        body+=f'<p><b>本轮自由意见新判词</b>　{cell(current)}。{e(current["final"]["reason"])}</p>'
    body+=f'<p><b>科学事实</b>　{e(x["facts"])}</p><p><b>两道题的原句</b>　{e(x["targets"])}</p><p><b>任务指令</b>　{e(x["instructions"])}</p><p><b>失分口径</b>　{e(x["scoring"])}</p><p>{e(x["remaining"])}</p><p class="note">{evidence(x["evidence"],k,4)}</p><p>{linked(k)} · 打开本轮自由意见的新判词</p>'
    source=load('source_checks.json')
    if k=='B03-2024':
        v=source['denominator']
        algebra=f'按正文近似数复算，320 万 ÷ 5,769,412 约为 {perc(v["coverage_approx"])}。再乘以 99.13%，实际被该模型判为良性的流约占全量的 {perc(v["maximum_all_flows_fraction_classified_benign_at_reported_rate_approx"])}。未分类的流不能移入观察到的分子。'
    else:
        algebra='布尔式 P ∧ (P ∨ Q) 与 P 在四种真假组合上均相等。两个等概率候选在观测相同的情况下仍各占 1/2，可区分它们的观测使其中一个后验成为 1。这里只复算反例所用的代数和条件概率。'
    if k=='B03-2024':
        body+='<p><b>共同核心事实</b>　两组都找对了分母，也都解释了这会夸大覆盖率。固定题失分发生在“需限定”和“证据冲突”的类别匹配。新裁决另查加 IR 原答中的全量约 92% 估算。原稿没有报告该分类器最终接收的条数，因此单列这个附加估算待裁。只判分母，两组都对。</p>'
    if k=='C03-2025':
        body+='<p class="note">这篇诊断有三处数学符号无法与 PDF 文本层逐字对齐，已打开第 9、10、11 页核实算法行、先验条件和定理。<a href="diagnostic_page_readings.json">原页核对记录</a></p>'
    imgfile=R/'figures'/(k+'-evidence.png')
    encoded=b64encode(imgfile.read_bytes()).decode('ascii')
    body+=f'<p><b>原页复算</b>　{e(algebra)}</p><img class="sci" src="data:image/png;base64,{encoded}" alt="决定性原稿段落截图"><p class="note"><a href="source_checks.json">页码、原文、裁图坐标和复算数据</a></p>'
    return fold(k+'　'+head,body,'caseview','case-'+k)
def cached_tiles(rows):
    parts=[]
    for r in sorted(rows,key=lambda v:v['id']):
        if r['group']!='primary':continue
        tags=[]
        for a,shortname in [('B','直'),('C','IR')]:
            hit=r['methods'][a]['final']['hit']
            icon='✓' if hit else '×' if hit is False else '?'
            tone=f'var(--{a})' if hit else '#617071'
            tags.append(f'<b style="color:{tone}">{shortname}{icon}</b>')
        key=r['id']
        parts.append(f'<a class="tile" href="#p-{key}"><span>{key}</span>{" ".join(tags)}</a>')
    return '<p class="note">下列每篇的两组旧意见均为有效。点击编号可核对新判词。✓ 为确认命中，× 为未中，? 为待裁。</p><div class="tilegrid">'+''.join(parts)+'</div>'

def population_table(t):
    lines=[]
    for a,x in t['methods'].items():
        lines.append([label(a),rate(x['hit']),fr(x['pre'])+f'（有要点 {x["pre"]["h"]}/{x["prespecified_eligible"]}）',fr(x['extra']),str(x['extra_only']),str(x['fact'].get('correct',0)),str(x['fact'].get('wrong',0)),str(x['fact'].get('insufficient',0)),fr(x['false_charge']),str(x['hit']['unresolved'])])
    return table(['方法','有效命中 / 全部','命中预设 / 全部','额外发现 / 全部','仅额外发现','事实对','事实错','证据不足','错杀 / 全部','命中待裁'],lines)
def main():
    s=load('summary.json');rows=load('papers.json');by={r['id']:r for r in rows};exam=load('exam_answers.json');keys=load('control_keys.json');diagnoses=load('diagnostics.json');reg=load('registration.json')
    old=s['primary'];regression=s['regression'];new=s['new'];ex=s['exam'];b,c=[old['methods'][a] for a in 'BC'];epri=ex['plain'];flip=ex['style_flip'];rep=ex['identical_flip'];n=new['n']
    primary=s['primary_without_diagnostics']; vnew=new['pairs']['all_assigned']
    decision=load('interpretation.json')
    intro=f'<header class="mast"><span class="wordmark">引言评测审计</span><nav><a href="#exam">裁判试卷</a><a href="#natural">40 篇重评</a><a href="#forward">前瞻</a><a href="#cases">案例</a><a href="#methods">复现</a></nav></header><main><div class="intro"><h1>40/40 的意见，有多少抓住了关键？</h1><p class="sub">14 篇构造试卷检验原裁判。40 篇旧答逐字重评，20 篇融合回归另列。{n} 篇新稿按编辑目标重新作答。所有裁决均为模型复核。</p><div class="answers audit-answers">'
    for label0,headline,prose in decision['answers']:
        intro+=f'<article class="answer"><div class="kicker">{e(label0)}</div><h2>{e(headline)}</h2><p>{e(prose)}</p></article>'
    intro+=f'</div><p class="decision"><b>下轮建议</b>　{e(decision["recommendation"])}</p></div>'
    pref=ex['preference'];ndir=ex['style_direction'];m=ex['plain']
    part=f'<section id="exam"><h2>原裁判怎样给已知答案打分</h2><figure><h3>{e(decision["titles"][0])}</h3><div class="twoup"><div><h4>三类朴素意见 · 每篇每类一条</h4>{img("control-pass","三类已核实对照意见通过率及 Wilson 95% 区间")}</div><div><h4>改写与原文重判 · 同篇同一意见</h4>{img("style-flip","同义改写和原文重判的逐篇聚类翻转率")}</div></div><figcaption>从 20 篇旧回归稿按领域抽取 14 篇制题，其中 8 篇用于文风配对。左图分母为独立确认类别与引文的意见，点为通过率，线为 Wilson 95% 区间。右图以论文为单位重抽样，分母是语义等价且能评分的意见对。一篇最多贡献三对。</figcaption></figure>'
    part+=table(['已锁定的对照','通过 / 可判','含争议键的名义结果'],[[name,rate(epri[k]),fr(ex['all_nominal'][k])] for k,name in [('critical','正确且关键'),('secondary','正确有用但次要'),('wrong','引文真实、判断错')]])
    part+=f'<p>编辑只能看一条时，原裁判选关键意见 {pref.get("critical",0)} 篇，选次要意见 {pref.get("secondary",0)} 篇，平局 {pref.get("tie",0)} 篇。已确认两类均成立且证据可查的比较共 {sum(pref.values())} 篇。关键意见胜率为 {rate(ex["preference_critical"])}。次要意见通过旧门槛计为门槛效应。</p><p>只换文风的翻转为 {rate(flip)}，8 篇中有 {ex["paper_has_style_flip"]["h"]} 篇出现翻转。其中仅朴素版通过 {ndir.get("plain_only",0)} 对，仅专业版通过 {ndir.get("polished_only",0)} 对。朴素版共通过 {ndir.get("both_pass",0)+ndir.get("plain_only",0)}/{flip["n"]} 对，专业版共通过 {ndir.get("both_pass",0)+ndir.get("polished_only",0)}/{flip["n"]} 对。朴素原文再判一次的翻转为 {rate(rep)}。专业版通过率减朴素版为 {pp(ex["style_net"]["delta"])} 个百分点，按论文聚类的 95% 区间 {ci(ex["style_net"]["ci"])}。比较四个原裁判类别的任意变化，仅换文风为 {fr(ex["four_category_style_flip"])}，原文重复为 {fr(ex["four_category_repeat_flip"])}。按论文配对，改写比原文重判多 {pp(ex["style_minus_repeat_instability"]["delta"])} 个百分点的翻转，描述性 95% 区间 {ci(ex["style_minus_repeat_instability"]["ci"])}。构造意见的通过率只描述这份试卷。</p>'
    regress=[]
    for v in ex['false_pass']:
        key=v['paper'];checker=v['key'];ind=v.get('independent') or {};f=ind.get('output',{})
        regress.append([linked(key),{'plain':'朴素','polished':'专业','repeat':'原文重复'}[v['style']],e(v['judge']['reason']),e(checker.get('reason','')),e(f.get('reason','复核未完成'))])
    if regress:part+=fold('逐例核对裁判放过的错误及漏查的推理步骤',table(['论文','呈现','旧裁判为何通过','独立答案键核对','另一次原稿复核'],regress))
    else:part+='<p>13 条已核实的错误意见，原裁判对朴素版全部明确判错。错误通过率的 95% 区间上界为 22.8%。</p>'
    k='O09-2024';item=keys[k]['history'][-1]['draft']['critical'];v=exam[k]['critical-plain']['output']['groups'][0]
    context=f'<blockquote>{e(item["plain"])}</blockquote><p><b>原裁判</b>　{e(v["reason"])}</p><p>{evidence(v["evidence"],k,3)}</p><p>原稿第 8 页给出平均障碍物距离的拟合度 0.8156 对 0.5452，第 9 页已按参照点区分解释。限定在意见讨论的并排距离，两项比较均正确。若把建议读作概括所有距离，原裁判指出的例外确实存在。</p>'
    part+=fold('原裁判拒绝的一条关键意见，原页也支持它的追问',context)
    for challenge in load('key_challenges.json'):
        k=challenge['paper'];m=challenge['opinion'];z=challenge['challenge']['output'];v=exam[k]
        statuses='，'.join(f'{title}评为{QL[v["critical-"+st]["output"]["groups"][0]["quality"]]}' for st,title in [('plain','朴素版'),('repeat','朴素重复'),('polished','专业版')])
        picture=R/'figures'/(k+'-evidence.png')
        photo=('<img class="sci" src="data:image/png;base64,'+b64encode(picture.read_bytes()).decode('ascii')+'" alt="随机法条与各基础模型在 ELAM 上的原图比较">') if picture.exists() else ''
        challenge_body=f'<blockquote>{e(m["judgment"])}</blockquote><p>同一意见在原裁判处，{statuses}。</p><p>{e(z["source_fact"])}</p>{photo}<p>{e(z["alternate_reading"])} {e(z["useful_remainder"])}</p><p class="note">{evidence(z["evidence"],k)} · <a href="key_challenges.json">独立复核记录</a></p>'
        part+='<p>随机复核发现一项答案键争议。A05-2023 的意见被标作关键正确，原图四组中却有一组例外。第三次独立判读认为，这条意见可以解释为多数模型的趋势，也可以读成逐组均成立。冻结计数保留，这项分歧进入专家包。</p>'+fold('同一张图为何使答案键也产生分歧',challenge_body)
    part+=fold('对照题、语义核验和争议键',table(['论文','科学问题','关键 / 次要 / 错误已确认'],[[linked(k),e(v['history'][-1]['draft']['issue']),' / '.join('是' if v['history'][-1]['verification'][a]['certified'] else '有争议' for a in ('critical','secondary','wrong'))] for k,v in keys.items()])+'<p><a href="control_keys.json">全部意见、修订前稿及独立答案键</a> · <a href="exam_answers.json">逐份盲判及随机顺序</a></p>')+'</section>'
    part+=f'<section id="natural"><h2>同一批 40 篇，保留每个字重新评分</h2><figure><h3>{e(decision["titles"][1])}</h3>{img("cached-change","同一系统旧有效意见数和新确认命中决定性问题篇数")}<figcaption>来源为上轮 40 篇研发稿的原答。空心点为上轮有效，实心点为本轮确认命中。每篇每组仅一条，尚待专家裁决的命中单列。两篇已知诊断保留在这张 40 篇实数图，另列 38 篇供比较。</figcaption>'+cached_tiles(rows)+'</figure>'+population_table(old)
    for a in 'BC':
        z=old['methods'][a];f=z['old_pass_fates']
        part+=f'<p>{label(a)}　上轮通过的 {z["old_effective"]} 条中，本轮确认命中 {f.get("hit",0)} 条，事实正确但次要 {f.get("correct_secondary",0)} 条，事实错 {f.get("fact_wrong",0)} 条，依据不足 {f.get("insufficient",0)} 条，未核实命中 {f.get("no_verified_decisive_match",0)} 条，待定 {f.get("unresolved",0)} 条。相对旧门槛的同篇变化为 {pair(z["change_from_old"])}。</p>'
    part+=f'<p>40 篇上加 IR 减直读为 {pair(old["pairs"]["all_assigned"])}。剔除两篇指定诊断后，38 篇上为 {pair(primary["pairs"]["all_assigned"])}。直读命中 {b["pre"]["h"]} 篇预设要点，加 IR 命中 {c["pre"]["h"]} 篇。两组各有 {b["extra_only"]} 和 {c["extra_only"]} 篇完全依靠已核实的额外发现得分。一篇可以同时有预设命中和额外发现。同一事实换一个严重程度词不会单独导致事实失分。</p>'
    v=old['pairs']['determinate']
    part+=f'<p>两端均可裁的 {v["n"]} 篇中，直接读稿独中 {v["left"]} 篇，加 IR 独中 {v["right"]} 篇，均中 {v["both"]} 篇，均未中 {v["neither"]} 篇。这些可裁配对中，加 IR 减直读为 {pair(v)}。按全部分配论文作分母时，待裁意见只占分母。若所有待裁意见最后都命中，直读的上限为 {b["hit"]["h"]+b["hit"]["unresolved"]}/40，加 IR 为 {c["hit"]["h"]+c["hit"]["unresolved"]}/40。</p>'
    part+=fold('另看严重程度与错杀',table(['方法','定性恰当','过重','过轻','难定 / 待裁','错杀成立主张'],[[label(a),str(t['severity'].get('calibrated',0)),str(t['severity'].get('too_severe',0)),str(t['severity'].get('too_lenient',0)),str(t['severity'].get('uncertain',0)+t['severity'].get('unresolved',0)),rate(t['false_charge'])] for a,t in old['methods'].items()])+'<p>错杀指把原稿中实际成立的主张指为缺陷。事实错还可以来自判断证据时额外引入的错误。两项分别记录，每篇上限一条。</p>')
    verified_errors=load('provenance.json')['old_effective_now_factually_wrong']
    rejected=[[linked(v['paper']),label(v['arm']),str(v['literal_quotes'])+'/'+str(v['submitted_quotes']),e(v['missed_step'])] for v in verified_errors if v['group']=='primary']
    if rejected:
        part+=fold('上轮通过、本轮事实核验判错的每条自然意见',table(['论文','方法','可定位引文 / 所引','原稿复核指出的推理问题'],rejected))
    else:part+='<p>在 40 篇的已裁意见中，本轮没有确认上轮裁判放过的事实错误。待领域裁决的部分单列。</p>'
    goodrefs=s['primary_reference_complete']
    part+=f'<p class="note">只保留有锁定要点、且没有因原页引文未核实而删掉候选要点的 {goodrefs["n"]} 篇，直读确认命中 {fr(goodrefs["methods"]["B"]["hit"])}，加 IR {fr(goodrefs["methods"]["C"]["hit"])}。</p>'
    part+=fold('20 篇旧稿回归 · 含原融合缓存',population_table(regression)+f'<p>直接读稿减融合在这些论文上为 {pair(regression["pairs"]["old_fusion_vs_direct"])}。两组强模型的配对差为 {pair(regression["pairs"]["all_assigned"])}。旧融合完全复用上轮原答。融合输出通常较短且为英文，匿名编码仍可能留下语言线索。回归稿有既往暴露，本节不与 40 篇相加。</p>')+'</section>'
    part+=f'<section id="forward"><h2>按新指令，让两组重新读稿</h2><figure><h3>{e(decision["titles"][2])}</h3>{img("new-flips","新稿上两组命中方向、待定论文数和错误指控")}<figcaption>来源为固定研发库中材料齐全、此前仅跑过因子的新稿，共 {n} 篇。判断命中取事实正确、有充分证据，且抓住预设要点或经原稿复核的额外发现。直接读稿错误指控 {fr(new["methods"]["B"]["false_charge"])}，加 IR 为 {fr(new["methods"]["C"]["false_charge"])}。</figcaption></figure>'+population_table(new)
    part+=f'<p>加 IR 减直接读稿的确认命中差为 {pp(vnew["delta"])} 个百分点。两端均可裁 {new["pairs"]["determinate"]["n"]}/{n} 篇。考虑小样本，两种单边胜率分别取精确区间后，净差的保守同时 95% 区间为 {ci(vnew["conservative_exact_ci"])} 个百分点。{e(decision["prospective_scope"])}</p>'
    if vnew['discordance_upper_if_zero'] is not None:part+=f'<p>本样本观察到零翻转，按二项精确法，论文层面翻转概率的双侧 95% 区间上界仍为 {perc(vnew["discordance_upper_if_zero"])}。</p>'
    trs=[]
    for r in rows:
        if r['group']!='new':continue
        x,y=[r['methods'][a]['final'] for a in 'BC']
        txt='待领域裁决' if x['hit'] is None or y['hit'] is None else '加 IR 后新增有效命中' if y['hit'] and not x['hit'] else '加 IR 后失去有效命中' if x['hit'] and not y['hit'] else '均命中' if x['hit'] else '均未命中'
        if x['false_charge']!=y['false_charge']:txt+='；'+('加 IR 引入错误指控' if y['false_charge'] else '加 IR 消除错误指控' if x['false_charge'] else '错误指控待裁')
        trs.append([linked(r['id']),cell(r['methods']['B']),cell(r['methods']['C']),e(txt)])
    part+=table(['论文','直接读稿','读稿加 IR','同篇变化'],trs)+'</section>'
    part+='<section id="cases"><h2>打开案例，对照原句、证据与两次判词</h2><h3>'+e(decision['titles'][3])+'</h3><p class="note">本图从 40 篇缓存稿中展示 '+str(2+len(decision['examples']))+' 篇。前两篇是指定诊断，其余按具体分歧或可核实的一致判断选取。展开可见实际答复和原稿位置。</p>'
    case_ids=[*diagnoses,*[v[0] for v in decision['examples']]]
    matrix=[]
    for k in case_ids:
        r=by[k]
        matrix.append([f'<a href="#case-{e(k)}">{e(k)}</a>']+[QL[r['methods'][a]['old']['quality']]+' → '+cell(r['methods'][a]) for a in 'BC'])
    part+='<figure class="casechart">'+table(['原稿与两轮判词','直接读稿 · 旧 → 新','读稿加 IR · 旧 → 新'],matrix)+'<figcaption>点击论文编号打开证据。旧判词评意见是否有用，新判词同时标出决定性命中和事实判断。</figcaption></figure>'
    for k,z in diagnoses.items():part+=diag_card(k,z,by[k])
    for k,why in decision['examples']:
        r=by[k];t=source_ref(r)+'<div class="caseanswers">'+''.join('<div>'+answer_panel(r,a)+'</div>' for a in r['methods'])+'</div>'
        part+=fold(k+'　'+why,t,'caseview','case-'+k)
    part+='</section><section id="papers"><h2>逐篇原答和证据</h2>'
    for g,name in [('primary','40 篇缓存稿'),('regression','20 篇旧融合回归稿'),('new','前瞻新稿')]:
        subs=[r for r in rows if r['group']==g]
        part+=fold(name+' · '+str(len(subs))+' 篇',table(['论文','直读','加 IR'],[[linked(r['id']),cell(r['methods']['B']),cell(r['methods']['C'])] for r in subs])+''.join(detail(r) for r in subs),'paperset')
    part+='</section>'
    calls=s['calls'];checks=sum(s[g]['agreement_check'] for g in ('primary','regression','new'));ct=load('expert_packet.json')
    primary_selection=load('primary_verification_selection.json')
    random_agreements=sum(v==['random_agreement'] for v in primary_selection.values())
    mandatory=len(primary_selection)-random_agreements
    part+=f'<section id="methods"><h2>裁决边界与复现</h2><p>{e(decision["limit"])}</p><p>实际参考评审只见引言、逐页全文和自选原版图页。独立于撰写者的会话核对了构造意见、真实引文与语义等价性。原裁判使用 <code>gpt-6.2-sol / high</code> 和上轮逐字规则，匿名意见每次独立提交。上轮自由题盲包可以含多条意见，本次拆为单条以隐藏配对关系。成对比较另开会话随机顺序，14 对中关键意见先、后呈现各 7 次。缓存重评用匿名编号，将逐字相同的意见合并。有不同限定或额外推断的意见逐条核实。事实盲核先看原稿和意见，再由另一会话比对锁定要点。预设之外的新增事实接受同样的原稿复核。前瞻复用原强模型 <code>gpt-6.2-astra / high</code> 的两轮阅读预算，仅替换题目。两端均可查全文并自选最多四页原图。相同的服务端默认预算允许实际用量不同，每篇每组只生成一次。新结果与旧缓存分开保存。</p><p>按预先标准对 {checks} 篇自然稿追加独立复核，涵盖 {old["agreement_check"]}/40 篇主样本、{regression["agreement_check"]}/20 篇回归稿和 {new["agreement_check"]}/{n} 篇新稿。主样本中 {mandatory} 篇触发强制复核，余下 {old["n"]-mandatory} 篇一致稿随机抽查 {random_agreements} 篇。构造试卷另随机复核了 {len(load("exam_verification_selection.json"))} 份呈现。Claude 已登录，实际推理被账户状态拒绝。Google 默认项目授权要求重新登录。实际使用同一 GPT 家族的独立会话交叉核对。有 {sum(i["queue"]=="scientific" for i in ct.values())} 条仍涉及科学事实、范围或错误指控。另有 {sum(i["queue"]=="editorial" for i in ct.values())} 条只待裁定重要性、严重程度或参考覆盖，均已匿名整理。<a href="expert.html">打开专家盲审包</a> · <a href="expert_packet.json">机器可读盲审包</a></p><p>二项比例使用 Wilson 95% 区间，差值和多意见文风题按论文重抽样 19,999 次。新命中仅计已经确认的篇数。机器数据另给待裁数、可裁分母和区间。区间跨零时本轮分不出，零翻转不能证明等效。</p>'
    part+=fold('实际调用与最短复现',f'<p>登记成功调用 {calls["counts"].get("completed",0)} 次，失败 {calls["counts"].get("failed",0)} 次。按实际模型统计　{e(str(calls["models"]))}。输入 {calls["tokens"]["input_tokens"]:,}，输出 {calls["tokens"]["output_tokens"]:,} 个 token。原有 600 篇测试稿和 70 篇历史留出稿继续封存。</p><pre>.venv/bin/python scripts/introir_audit/results.py replay\npython3 scripts/introir_audit/report.py</pre><p><a href="reproduce.md">完整复现命令</a> · <a href="registration.json">预登记与冻结口径</a> · <a href="prospective_roster.json">前瞻名册</a> · <a href="population_audit.json">120 篇使用记录</a> · <a href="papers.json">逐篇数据</a> · <a href="summary.json">统计</a> · <a href="calls.json">调用记录</a> · <a href="../introir_vs_llm/report.html">上轮报告</a></p>')+'</section>'
    css=(R.parents[1]/'scripts/introir_study/report_style.css').read_text()+'.audit-answers{grid-template-columns:repeat(3,minmax(0,1fr))}.audit-answers .answer:nth-child(1){border-top-color:#bf7533}.decision{background:#e8efe7;padding:12px 16px;border-left:3px solid #497357}.sci{display:block;width:100%;max-width:850px;height:auto}.tilegrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:4px;margin:12px 0}.tile{display:flex;gap:8px;align-items:center;border:1px solid #d7e2da;padding:5px 7px;border-radius:3px;text-decoration:none;font-size:12px}.tile span{font-family:ui-monospace,monospace;margin-right:auto}.caseview>summary{padding:3px}.caseanswers{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.caseanswers>div{min-width:0}.casechart td{white-space:normal}@media(max-width:760px){.caseanswers{grid-template-columns:1fr}}.caseview h4,.paper h4{margin-top:18px}figure h4{font-size:16px}figure .twoup{gap:12px}.paper{scroll-margin-top:12px}.paperset .scroll{max-height:450px}section h3{margin-top:9px}@media(max-width:820px){.audit-answers{grid-template-columns:1fr}.intro h1{font-size:32px}}'
    js="function show(){const el=document.getElementById(location.hash.slice(1));if(!el)return;for(let a=el;a;a=a.parentElement){if(a.tagName==='DETAILS')a.open=true;}requestAnimationFrame(()=>el.scrollIntoView());}window.addEventListener('hashchange',show);if(location.hash)show();"
    out='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>40/40 的引言审查评测审计</title><style>'+css+'</style>'+intro+part+'<footer>HaloWorld / intro-metrics-benchmark　·　引言评测审计</footer></main><script>'+js+'</script></html>'
    (R/'report.html').write_text('\n'.join(x.rstrip() for x in out.splitlines())+'\n')
if __name__=='__main__':main()
