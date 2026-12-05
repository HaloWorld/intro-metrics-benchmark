"""Build the offline Chinese report from the committed observations."""
from pathlib import Path
from html import escape
from collections import Counter
import base64,json
ROOT=Path(__file__).resolve().parents[2]/'reports/introir_metric_diagnosis'
MET=['legacy','decisive','pair']
NAME={'legacy':'有用门槛','decisive':'关键命中','pair':'同篇盲选','B':'直接读稿','C':'加 IntroIR'}
TYPE={'fact':'事实削弱','importance':'重要性削弱','style':'同义改写','repeat':'原样重复','weakened':'两类削弱合计','noise':'两类对照合计'}
CAT={'correct':'判对','reversed':'判反','tie':'打平','undetermined':'待定','artificial':'制造差异'}
RAW={'B':'直读胜','C':'加 IR 胜','undetermined':'待定','tie':'平局','equal_useful':'两条都可用','both_no_value':'两条均无价值','insufficient':'证据不足',
     'tie_subtype_differs':'均判平，价值定性不同','agreed_direction':'两次同向','source':'引文位置待核','order_or_session_disagreement':'换序两判不一致'}
FACT={'correct':'成立','wrong':'有误','insufficient':'无法核实','unresolved':'待裁','abstain':'弃权'}
EXTRA={'none':'无独立附带主张','verified':'已核实','wrong':'有误','unverified':'尚未核实'}
def get(f):return json.loads((ROOT/f).read_bytes())
def e(x):return escape(str(x),quote=True)
def pct(v):return f'{100*v:.1f}'.removesuffix('.0')+'%'
def point(v):return ('+' if v>0 else '−' if v<0 else '')+f'{100*abs(v):.1f}'.removesuffix('.0')
def interval(x):return f'{point(x[0])} 至 {point(x[1])}'
def tally(v,c):return v['counts'].get(c,0)
def table(head,rows,cl=''):
    return '<div class="scroll '+cl+'"><table><thead><tr>'+''.join('<th>'+i+'</th>' for i in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(c)+'</td>' for c in r)+'</tr>' for r in rows)+'</tbody></table></div>'
def fold(title,body,ident=''):
    attr=' id="'+e(ident)+'"' if ident else ''
    return '<details'+attr+'><summary>'+e(title)+'</summary>'+body+'</details>'
def image(f,alt):
    path=ROOT/'figures'/f
    return '<img alt="'+e(alt)+'" src="data:image/'+('svg+xml' if path.suffix=='.svg' else 'png')+';base64,'+base64.b64encode(path.read_bytes()).decode()+'">'
def pdf(k,page=None):return '../../local/seed120/pdfs/'+k+'.pdf'+('#page='+str(page) if page else '')
def ev(k,items):
    return '<ul class="references">'+''.join(f'<li>“{e(x["quote"])}”　<a href="{pdf(k,x["page"])}">第 {x["page"]} 页</a></li>' for x in items)+'</ul>'
def msg(k,x):
    return f'<blockquote>{e(x["quote"])}</blockquote><p>{e(x["interpretation"])}</p><p>{e(x["judgment"])}</p><p>{e(x.get("importance",""))}</p>'+ev(k,x['evidence'])
def mark(x):return '命中' if x is True else '未中' if x is False else '待裁'
def tag(x):return '<span class="tag '+('pending' if x=='undetermined' else e(x))+'">'+e(RAW.get(x,x))+'</span>'
def side_in_order(order):return '左为'+NAME[order[0]]+'，右为'+NAME[order[1]]
def row_v(r,m):return tag(r['metrics'][m]['value'])
def card(k,st,ballots,showraw=True):
    out='<div class="paircols">'
    for a,col in [('B','blue'),('C','green')]:
        v=st['methods'][a];orig=v['answer'];f=v['decisive']
        out+=f'<article class="{col}"><h4>{NAME[a]}</h4>'+msg(k,orig)
        out+=f'<p class="small"><b>原有用判词</b>　{e(v["legacy"])}</p><p class="small"><b>关键命中</b>　{mark(f["hit"])}。{e(f.get("reason",""))}</p>'
        out+='</article>'
    out+='</div>'
    out+=table(['有用门槛','关键命中','同篇盲选'],[[row_v(st,m) for m in MET]])
    for j,b in enumerate(ballots):
        x=b['output'];reason=x['reason'];facts=[]
        for i,direction in enumerate(['left','right']):
            side=x[direction];who=NAME[b['order'][i]]
            facts.append(who+'核心'+FACT.get(side['fact'],side['fact'])+'，附带推断'+EXTRA.get(side['extra'],side['extra'])+'。'+side['extra_detail'])
        out+=fold('盲选第 '+str(j+1)+' 次　'+side_in_order(b['order']),'<p>'+e(reason)+'</p><p>'+e(' '.join(facts))+'</p>'+ev(k,x['decisive_evidence'])+('<p>裁判引文机械定位未通过。</p>' if not b['source_ok'] else ''))
    return out
def figs(v,systems,head):
    st=v['metrics'];data=systems['summary']
    arr=[]
    rows=[[NAME[m],f'{tally(st[m]["fact"],"correct")}/10',f'{tally(st[m]["importance"],"correct")}/10',f'{tally(st[m]["weakened"],"correct")}/20'] for m in MET]
    arr.append('<figure><div class="kicker">实质削弱 · 留出 10 篇，20 对</div><h2>'+e(head[0])+'</h2>'+image('weakened.svg','三种指标在预设实质削弱上的正确降分次数')+table(['指标','事实','重要性','合计'],rows,'mini')+'<figcaption>每篇各一对。事实方向有 10 份原稿依据，重要性有 4 对获得独立确认。其余 6 对保留作待定。</figcaption></figure>')
    rows=[[NAME[m],f'{tally(st[m]["style"],"artificial")}/10',f'{tally(st[m]["repeat"],"artificial")}/10',f'{tally(st[m]["noise"],"undetermined")}/20'] for m in MET]
    arr.append('<figure><div class="kicker">无实质改动 · 同 10 篇，20 对</div><h2>'+e(head[1])+'</h2>'+image('noise.svg','紫色为同义改写，灰色为原文重复，显示产生确定偏好的次数')+table(['指标','同义改写','原样重复','合计待定'],rows,'mini')+'<figcaption>紫色为同义改写，灰色为原样重复。条形只计给等价意见分出高低。转为待定的次数在下文另列。</figcaption></figure>')
    rows=[[NAME[m],*[f'{data[m]["counts"][z]}/40' for z in ('B','C','tie','undetermined')]] for m in MET]
    arr.append('<figure><div class="kicker">真实原答 · 同批 40 篇</div><h2>'+e(head[2])+'</h2>'+image('systems.svg','直读胜、加 IR 胜、打平及待定的全部论文计数')+table(['指标','直读胜','IR 胜','平','待定'],rows,'mini')+'<figcaption>依次为蓝色直读胜、绿色加 IR 胜、灰色平局、棕色待定。双边得分均可裁决时才判平。盲选列为模型回顾性判断。</figcaption></figure>')
    return '<div class="figgrid">'+''.join(arr)+'</div>'
def validate_section(v,keys,control,ballots):
    st=v['metrics']
    rows=[]
    for t in ['fact','importance','weakened']:
        for m in MET:
            z=st[m][t];counts=[tally(z,c) for c in ('correct','reversed','tie','undetermined')]
            lo,hi=z['direction_ci'];ci=pct(lo)+'–'+pct(hi)
            rows.append([TYPE[t],NAME[m],*counts,z['n'],str(z['certified']),ci])
    out='<section class="section" id="valid"><h2>能分出哪种质量差异</h2><p>对事实题，相关表格、陈述或公式能确定哪一侧错了。重要性题另要求两条意见都正确，且只改变一个编辑关注点。十对中五对的独立评审认为原稿足以判事实，仍不足以决定哪一条应优先。还有一对把全组均值换成单列数值，同时改变了事实焦点。六对均未用原拟答案给指标判错。</p>'
    out+=table(['题型','指标','判对','判反','打平','无法判断','全部','键可判','确认判对率 95% 区间'],rows)
    ii=[r for r in v['rows'] if r['kind']=='importance' and r['certified']]
    out+='<p>单看独立复核支持方向的 '+str(len(ii))+' 对重要性题，下面列出三种指标能辨明方向的次数。这里的参照来自独立模型读稿，编辑排序仍待人类确认。</p>'
    out+=table(['指标','判对','判反','打平','无法判断','可判参考对数'],[[NAME[m],*[sum(r['metrics'][m]['result']==s for r in ii) for s in ('correct','reversed','tie','undetermined')],len(ii)] for m in MET])
    rows=[]
    for t in ('style','repeat'):
        for m in MET:
            z=st[m][t];rows.append([TYPE[t],NAME[m],tally(z,'tie'),tally(z,'artificial'),tally(z,'undetermined'),z['n'],z['changes_including_pending'] if m!='pair' else '不适用',z['order_or_session_disagreement'] if m=='pair' else '不适用'])
    out+='<h3>等价意见有没有被分出高低</h3>'+table(['题型','指标','正确打平','虚假差异','无法判断','全部','含待裁的状态变化','两次换序分歧'],rows)
    out+='<p>单条指标另记通过、未通过、待定之间的变化。相同原文用不同匿名编号和独立会话重判；同篇盲选则让两个独立会话分别看到相反顺序。两次意见不一致保留为待定。</p>'
    threshold_rows=[]
    for t in ('fact','importance'):
        for m in ('legacy','decisive'):
            pairs=[r['metrics'][m]['states'] for r in v['rows'] if r['kind']==t]
            tally_states=Counter(tuple(p) for p in pairs)
            threshold_rows.append([TYPE[t],NAME[m],tally_states[True,True],tally_states[False,False],
                                   tally_states[True,False],tally_states[False,True],sum(None in p for p in pairs),len(pairs)])
    out+=fold('单条评分为何没把两条拉开',table(['题型','指标','两条均过','两条均未过','仅原意见过','仅改后意见过','有待裁','全部'],threshold_rows)+'<p>这里列实际打出的分数。对于参照方向仍有争议的 6 对重要性试题，评分方向仍然展示，判对和判反不靠出题人原拟分类决定。</p>')
    out+='<h3>预先约定的使用门槛</h3><p>事实与重要性分别至少有 5 对可核实方向。每类至少一半、两类合计至少三分之二的全部预设削弱须判对，最多判反一对。两类等价对照至少三分之二明确判平，制造差异不超过四分之一。门槛在新试卷作答前写定。</p>'
    tests={'reference_minimum':'参考数量','each_damage':'每类削弱','damage':'总削弱','reversals':'判反次数','equal':'等价打平','false_direction':'虚假偏好'}
    out+=table(['指标',*tests.values(),'可用于总体推断'],[[NAME[m],*['通过' if v['gate'][m]['tests'][s] else '未过' for s in tests],'是' if v['gate'][m]['eligible'] else '否'] for m in MET])
    rows=[]
    for comparator,x in v['differences'].items():
        a,b=comparator.split(' minus ');rows.append([NAME[a]+' 减 '+NAME[b],point(x['weakened']['delta'])+'（'+interval(x['weakened']['ci'])+'）',point(x['noise']['delta'])+'（'+interval(x['noise']['ci'])+'）'])
    out+=fold('同篇配对差与不确定性',table(['指标比较','认出削弱 · 百分点（95% 区间）','制造虚假差异 · 百分点（95% 区间）'],rows)+'<p>区间按论文整块重抽样 19,999 次。单类一篇一对的比例给 Wilson 区间。同篇四对没有当成四篇；零次翻转也不能证明一般情况下不会翻转。</p>')
    look={(r['paper'],r['kind']):r for r in v['rows']}
    details=''
    for k,by in keys.items():
        line=''
        for typ,key in by.items():
            names={'fact':['ft','ff'],'importance':['major','minor'],'style':['major','style'],'repeat':['major','copy']}[typ]
            msglist=control[k]['messages'];chk=key['check']['output']
            x=look[k,typ]
            body='<p>参考依据　'+e(chk['reason'])+'</p>'+ev(k,chk['evidence'])
            if typ=='fact':body+='<p>原页复核　'+e(get('physical_fact_checks.json')[k]['body_check'])+'</p>'
            if not key['certified']:body+='<p><b>这一对没有锁定可靠方向。</b> '+e(chk['expert_question'])+'</p>'
            body+='<div class="paircols">'+''.join('<article><h4>'+e(n)+'</h4>'+msg(k,msglist[c])+'</article>' for n,c in zip(['呈现一','呈现二'],names))+'</div>'
            def side_choice(letter):return '呈现一' if letter==names[0] else '呈现二' if letter==names[1] else RAW.get(letter,letter)
            def two_states(m):
                z=x['metrics'][m]
                if m=='pair':return '原顺序和反顺序各一票，见下方'
                return ' / '.join(('通过' if val else '未通过') if val is not None else '待裁' for val in z['states'])
            body+=table(['指标','呈现一 / 呈现二','实测选择','参照判定'],[[NAME[m],two_states(m),e(side_choice(x['metrics'][m]['value'])),CAT[x['metrics'][m]['result']]] for m in MET])
            for j,bal in enumerate(ballots[k][typ]):
                y=bal['output'];body+=fold('匿名换序 '+str(j+1)+' 的原判词','<p>左为'+side_choice(bal['order'][0])+'，右为'+side_choice(bal['order'][1])+'。'+e(y['reason'])+'</p>'+ev(k,y['decisive_evidence']))
            line+=fold(TYPE[typ]+'　'+('答案已核实' if key['certified'] else '参照待裁'),body)
        details+=fold(k+'　四对完整意见及证据',line,'v-'+k)
    out+=fold('展开全部 40 对留出意见、独立参照与实测判词',details)
    return out+'</section>'
def main():
    v=get('validation.json');sysdata=get('systems.json');votes=get('retrospective_ballots.json');keys=get('reference_keys.json');ctl=get('controlled.json')
    reg=get('registration.json');hist=get('prior_recount.json');src=get('diagnostic_source_index.json');edit=get('interpretation.json');prov=get('provenance.json')
    by={r['id']:r for r in sysdata['rows']};ss=sysdata['summary'];nav='<header><strong>引言评测诊断</strong><nav><a href="#valid">指标验证</a><a href="#cases">案例</a><a href="#reading">16 篇深读</a><a href="#systems">40 篇回顾</a><a href="#methods">复现</a></nav></header>'
    html=nav+'<main><div class="hero"><h1>两条都“有用”，编辑该先看哪一条？</h1><p class="deck">从两轮原判词复算，直读与加 IR 都有 40/40 条有用意见。换成关键命中，每组各有 32 篇确认命中、2 篇确认未中、6 篇待裁。</p><p class="verdict">'+e(edit['lead'])+'</p></div>'
    html+=figs(v,sysdata,edit['titles'])
    html+=validate_section(v,keys,ctl,get('validation_ballots.json'))
    html+='<section class="section" id="cases"><h2>同分的意见，到底差在哪里</h2>'
    for c in edit['cases']:
        k=c['id'];r=by[k]
        html+=f'<article class="case"><h3>{k}　{e(c["title"])}</h3><p>{e(c["evidence"])}</p>'+ev(k,c['quotes'])
        if k=='B04-2025':
            html+=fold('查看物理第 7 页图 3 的原始行列与数值','<figure class="original">'+image('B04-2025-fig3.png','原稿图三，第三行第一列为 0.74，第一行第三列为 0.05')+'<figcaption>纵轴给出分母。读第三行第一列和第一行第三列，观察方向改变后的两个比例。</figcaption></figure>')
        html+='<p><b>对编辑的影响</b>　'+e(c['interpretation'])+'</p>'+card(k,r,votes[k])+'</article>'
    html+='</section><section class="section" id="reading"><h2>逐篇深读的 8 篇与 8 篇</h2><p>先按完整原句字段取出全部 8 篇不同记录，再用预登记种子 20261206 从原句相同的 32 篇中抽 8 篇。核对原稿后，B06-2023 只是同一定理的不同转录。下表保留原始分层。诊断样本的选取刻意强调差异，不用来估计系统总体胜率。</p>'
    for lab,ks in [('引文文本不同的 8 篇',reg['diagnostic_different']),('原句相同、随机抽中的 8 篇',reg['diagnostic_same'])]:
        summary=[];read_counts=Counter()
        for k in ks:
            r=by[k];b=r['source_reading'];x=b['output']
            source={'same_statement':'同一陈述','different_statements':'不同陈述','overlap':'部分重叠','uncertain':'待核'}[x['source_relation']]
            desc='<p class="note">'+side_in_order(b['order'])+'。'+e(x['comparison'])+'</p><p>'+e(x['claim_relation'])+'</p>'+ev(k,x['decisive_evidence'])
            if not b['source_ok']:desc+='<p>有引文因文本层断行而机械定位失败。逐项原页核对见证据索引。</p>'
            desc+=f'<p>共回查 {len(src[k]["checked_pages"])} 个物理页。<a href="#paper-{k}">打开两组逐字原答及全部判词</a></p>'
            vote=x['choice'];choice=b['order'][['left','right'].index(vote)] if vote in ('left','right') else vote
            read_counts[choice]+=1
            summary.append([k,source,fold('原稿核查',desc),tag(choice),row_v(r,'pair')])
        html+='<h3>'+lab+'</h3><p>独立逐篇深读中，直读更有价值 '+str(read_counts['B'])+' 篇，加 IR 更有价值 '+str(read_counts['C'])+' 篇，同样有价值 '+str(read_counts['equal_useful'])+' 篇。这是诊断读稿会话的编辑判断。</p>'+table(['论文','原稿对应关系','选句、证据与编辑后果','独立深读','两次同篇盲选'],summary)
    html+='</section><section class="section" id="systems"><h2>40 篇真实原答的回顾性比较</h2><p>'+e(edit['systems'])+'</p>'
    rr=[]
    for m in MET:
        a=ss[m];counts=a['counts'];rr.append([NAME[m],*[str(counts[k]) for k in ('B','C','tie','undetermined')],str(a['n']),point(a['net'])+'（'+interval(a['ci'])+'）'])
    html+=table(['指标','直读胜','加 IR 胜','平局','待定','全部','加 IR 净胜 · 百分点（95% 区间）'],rr)
    bb=ss['pair'];lo,hi=bb['unresolved_range'];sub=bb['subtypes'];s2=sysdata['nonvalidation_sensitivity']['pair']
    html+=f'<p>盲选平局中，两次均判同样有价值 {sub.get("equal_useful",0)} 篇，两次均判无价值 {sub.get("both_no_value",0)} 篇，均判平但价值定性不同 {sub.get("tie_subtype_differs",0)} 篇。待定中，换序或重复会话分歧 {sub.get("order_or_session_disagreement",0)} 篇，主张材料不足 {sub.get("insufficient",0)} 篇，引文未核实 {sub.get("source",0)} 篇。若把待定分别全判给两端，净胜差的可能范围为 {point(lo)} 至 {point(hi)} 个百分点。区间只描述这批论文和这套模型判词。</p>'
    if ss['legacy']['discordance_upper'] is not None:
        html+=f'<p>旧有用门槛在 40 篇没有产生胜负，配对重抽样区间在零点退化。按独立抽篇的二项模型，零次胜负对应的两侧 95% 精确区间上限仍为 {pct(ss["legacy"]["discordance_upper"])}。</p>'
    html+=f'<p class="note">另看未参与本轮构造试题的 {s2["n"]} 篇，盲选直读胜 {s2["counts"]["B"]}，加 IR 胜 {s2["counts"]["C"]}，平 {s2["counts"]["tie"]}，待定 {s2["counts"]["undetermined"]}。40 篇原本就已接受两轮评测。构造题和真实系统比较不合并计数。</p>'
    for r in sysdata['rows']:
        k=r['id'];html+=fold(k+'　'+r['title']+'　·　'+RAW[r['metrics']['pair']['value']],'<p><a href="'+pdf(k)+'">本地同版 PDF</a>　<a href="'+e(r['url'])+'">登记来源</a></p>'+card(k,r,votes[k]),'paper-'+k)
    html+='</section><section class="section" id="methods"><h2>可以据此做什么决策</h2><p class="verdict">'+e(edit['decision'])+'</p>'
    html+='<p>编辑重要性没有人类盲评答案。已整理 80 对匿名意见和 40 份同版原稿，专家可离线选择、写明页码及理由并导出自己的判词。盲包隐藏系统、构造类别、参考键及已有评分。<a href="expert_review.html">打开匿名评审表</a> · <a href="../../local/introir-metric-diagnosis/anonymous-expert-packet.zip">下载含原稿的完整盲包</a></p>'
    html+=fold('原有记录、模型与冻结顺序',f'<p>原始 40 篇的有用标签逐条回接到盲包意见 ID。关键命中从初评、独立复核、仲裁和待裁字段重建。上轮关键与次要成对的可判样本为 12，关键意见 12 胜；同一轮 14 条已核实次要意见单独评分通过 5 条。那批论文只作开发依据，均已从本轮 10 篇留出验证排除。16 篇深读稿和以前展示的案例也不参与留出验证。留出是按本轮定规则所用论文隔开，库内这些论文此前已有真实系统回答。</p><p>事实削弱只替换一个槽，保留其他字段和真实正文引用；重要性只换同一问题的编辑关注点。没有改变任何系统原答。有用门槛复用原提示词，构造意见每份单独匿名投递。关键命中复用已有原稿参考、事实与决定性判断、独立复查和待裁口径。保留旧系统得分不重采样。全新的同篇盲选看不到旧判词、结构信号或参考答案。两次读取完全相同的整篇原稿和原页，独立对调左右，只有两次同向才确认偏好。</p><p>构造者 gpt-6.2-astra，独立答案核对和诊断深读 gpt-6.1-terra，旧有用评分和新盲选 gpt-6.2-sol，均为 high。关键命中沿用上轮三个模型分工。不同会话同属 GPT 家族。成功调用 {prov["completed"]} 次，失败尝试 {prov["failed"]} 次，遇限流为等待服务恢复而中断 {prov["transport_interrupted"]} 次。逐次指纹和真实用量可查。公式量词按原版逐项确认，机器引文匹配失败记录也保留。600 篇正式测试稿和 70 篇历史留出稿继续封存。</p>')
    html+='<p>离线复算统计并重建页面</p><pre>.venv/bin/python scripts/metric_diagnosis/score.py replay\npython3 scripts/metric_diagnosis/render.py</pre><p><a href="reproduce.md">完整复现命令</a> · <a href="registration.json">预登记</a> · <a href="prior_recount.json">旧指标重算</a> · <a href="validation.json">逐对验证结果</a> · <a href="systems.json">40 篇原答与逐篇结果</a> · <a href="diagnostic_source_index.json">诊断原文证据</a> · <a href="physical_fact_checks.json">事实键的原页核对</a> · <a href="retrospective_ballots.json">两次盲选原判词</a> · <a href="calls.json">调用记录</a> · <a href="provenance.json">冻结顺序与完整性检查</a></p></section><footer>Intro Metrics Benchmark · 评测指标诊断实验</footer></main>'
    script="function jump(){const el=document.getElementById(location.hash.slice(1));if(!el)return;for(let a=el;a;a=a.parentElement)if(a.tagName==='DETAILS')a.open=true;requestAnimationFrame(()=>el.scrollIntoView());}window.addEventListener('hashchange',jump);if(location.hash)jump();"
    css=Path(__file__).with_name('report.css').read_text()
    doc='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>引言审稿指标诊断</title><style>'+css+'</style>'+html+'<script>'+script+'</script></html>'
    (ROOT/'report.html').write_text('\n'.join(s.rstrip() for s in doc.splitlines())+'\n')
if __name__=='__main__':main()
