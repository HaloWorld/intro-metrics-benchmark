"""Build a single offline Chinese report from the archived per-paper measurements."""
from collections import Counter
import base64
from html import escape
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean

from score import OUT,load_rows

HERE = Path(__file__).resolve().parent
def get(name): return json.loads((OUT/name).read_text())
def pct(x): return "待定" if x is None else f"{x*100:.1f}%"
def interval(c): return "待定" if not c else f"{pct(c[0])}–{pct(c[1])}"
def measured(r): return "缺记录" if r.get("value") is None else f'{pct(r["value"])}（{interval(r["ci"])}）'
def wilson(count,n):
    z=1.95996398454;p=count/n;den=1+z*z/n
    mid=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [mid-half,mid+half]
def link(url,title): return f'<a href="{escape(url,quote=True)}">{escape(title)}</a>'
def table(head,rows):
    return ('<div class="scroll" tabindex="0"><table><thead><tr>'+''.join(f'<th scope="col">{v}</th>' for v in head)
            +'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{c}</td>' for c in row)+'</tr>' for row in rows)
            +'</tbody></table></div>')
def card(n,label,note):
    return f'<div class="metric"><strong>{n}</strong><b>{label}</b><small>{note}</small></div>'


def forest(rows):
    height = 52+len(rows)*42
    def x(v): return 265+480*v
    shapes=[]
    for tick in [0,.25,.5,.75,1]:
        color="#849899" if tick==.5 else "#d9e2e0"
        shapes.append(f'<path d="M{x(tick)} 20 V{height-24}" stroke="{color}" stroke-dasharray="3 4"/>'
                      f'<text x="{x(tick)}" y="{height-6}" text-anchor="middle">{int(tick*100)}%</text>')
    for i,(title,stat,color) in enumerate(rows):
        if stat.get("value") is None: continue
        y=28+i*42; lo,hi=stat["ci"];value=stat["value"]
        shapes.append(f'<text x="13" y="{y+5}">{escape(title)}</text>'
                      f'<path d="M{x(lo)} {y}H{x(hi)} M{x(lo)} {y-5}v10 M{x(hi)} {y-5}v10" fill="none" stroke="{color}" stroke-width="2.5"/>'
                      f'<circle cx="{x(value)}" cy="{y}" r="5.6" fill="{color}"/>'
                      f'<text x="754" y="{y+5}">{pct(value)} · {interval([lo,hi])}</text>')
    return (f'<div class="plotwrap"><svg class="plot" viewBox="0 0 950 {height}" role="img" aria-label="同届排对率和按论文估计的95%区间" '
            f'xmlns="http://www.w3.org/2000/svg" font-size="14" fill="#17383b">{"".join(shapes)}</svg></div>')


def hists(rows,editions):
    groups=[[r["intro"] for r in rows if r["edition"] in editions and r["grade"]==g] for g in [0,1,2]]
    colors=["#315d91","#99682e","#08786f"];names=["Poster","Spotlight","Oral"]
    floor=min(min(v) for v in groups); top=15
    peak=max(max(Counter(v).values()) for v in groups)
    shapes=[]
    for g,vals in enumerate(groups):
        y=40+g*69; counts=Counter(vals)
        shapes.append(f'<text x="15" y="{y+9}">{names[g]} · {len(vals)} 篇</text>')
        for i,score in enumerate(range(floor,top+1)):
            pos=170+i*min(98,710/(top-floor+1)); h=40*counts[score]/peak
            shapes.append(f'<rect x="{pos}" y="{y+17-h}" width="28" height="{h}" fill="{colors[g]}"/>'
                          f'<text x="{pos+14}" y="{y+12-h}" text-anchor="middle">{counts[score]}</text>')
            if g==2:shapes.append(f'<text x="{pos+14}" y="{y+42}" text-anchor="middle">{score} 分</text>')
    return (f'<div class="plotwrap"><svg class="plot" viewBox="0 0 920 235" role="img" aria-label="四届各档引言分的人数分布" '
            f'xmlns="http://www.w3.org/2000/svg" font-size="14" fill="#17383b">{"".join(shapes)}</svg></div>')

def power_bars(design,alt_trials):
    ns=design["null_families"]
    entries=[("百个噪声，逐个过线",design["false_family_single"],ns,"#99682e"),
             ("百个噪声，按百次校正",design["false_family_corrected"],ns,"#08786f"),
             ("真实 55%，预先指定一列",round(alt_trials*design["power"]["0.55"]["single"]),alt_trials,"#335d92"),
             ("真实 55%，按百次校正",round(alt_trials*design["power"]["0.55"]["family"]),alt_trials,"#335d92")]
    shapes=[]
    for i,(label,count,n,color) in enumerate(entries):
        y=18+35*i;w=450*count/n
        shapes.append(f'<text x="14" y="{y+14}">{label}</text><rect x="220" y="{y}" width="450" height="17" rx="2" fill="#e9efed"/>'
                      f'<rect x="220" y="{y}" width="{w}" height="17" rx="2" fill="{color}"/><text x="685" y="{y+14}">{count:,}/{n:,} · {pct(count/n)}</text>')
    return '<div class="plotwrap"><svg class="plot" viewBox="0 0 905 165" role="img" aria-label="模拟中误报和检出的原始次数" xmlns="http://www.w3.org/2000/svg" font-size="14" fill="#17383b">'+''.join(shapes)+'</svg></div>'

def examples(rows,phase):
    paper={r["id"]:r for r in rows}
    areas=get("areas_2026.json")
    models={r["id"]:r for r in get(phase+"_readings.json")["rows"] if r["valid"]}
    choices={}
    for h in models:
        if paper[h]["grade"]!=2:continue
        for l in models:
            if paper[l]["grade"]!=0 or not areas.get(h) or areas[h]!=areas.get(l):continue
            delta=models[h]["peer_score"]-models[l]["peer_score"]
            if delta==0:continue
            flag=delta>0
            token=sha256(("pair-example|"+h+"|"+l).encode()).hexdigest()
            if flag not in choices or token<choices[flag][0]:choices[flag]=(token,h,l)
    example=[]
    for flag in [True,False]:
        if flag not in choices:continue
        _,h,l=choices[flag]
        for k in [h,l]:
            s=paper[k];m=models[k]
            ratings="、".join(f'{n:g}' for n in s["early"])
            example.append(["引言排对" if flag else "引言排反","Oral" if k==h else "Poster",
                            link(s["forum"],k),m["peer_score"],m["rubric"],f'{ratings}（均值 {fmean(s["early"]):.2f}）',
                            escape(m["quote"])])
    return ('<details><summary>查看两对同研究方向的实际论文、原文短引和分数</summary><p>在本批同方向的配对中，分别取固定哈希顺序下第一对严格排对、第一对排反的样本。每行列出读者实际引用且已在匿名引言中逐字匹配的片段。</p>'
            +table(["配对","官方档次","论文论坛 ID","引言贡献分","旧卡","当时各位评审给分","读者所引原文"],example)+'</details>') if example else ""


def main():
    rows=load_rows(); data=get("results.json"); E=data["editions"]; h=data["historical_four_editions"]
    cn=get("controls.json"); design=cn["designs"]; full=design["ICLR_2026"]; dist=get("distributions.json")
    reads=get("reader_results.json"); phases=reads["phases"]
    phase=next(k for k in ("margin_main","margin_pilot","repair_main","repair_pilot","main","pilot") if k in phases)
    fresh=phases[phase]; m=fresh["scores"]["peer_score"]
    version=phase.partition("_")[0] if "_" in phase else ""
    pilot_raw=get((version+"_" if version else "")+"pilot_readings.json")
    main_name={"margin_main":"独立扩样","margin_pilot":"第三次先导","repair_main":"第二版扩样","repair_pilot":"第二次先导","main":"第一版扩样","pilot":"首次先导"}[phase]
    historical=h["intro"]; hist_eds=historical["editions"]; early=E["ICLR 2026"]["early"]
    frac=m.get("value"); confident=frac is not None and m["ci"][0]>.5
    verdict=("这批引言给出了可辨认的正向排序。" if confident else "这批引言能否稳定排出高档稿，本轮分不出。")
    if frac is not None and m["ci"][1]<.5: verdict="这批引言的排序方向与较高档次相反。"
    if not pilot_raw["technical_pass"]:
        verdict+=" 先导未达到事先登记的有效输入与回答比例，扩样未启动。"
    main_comparison=""
    if phase=="margin_main":
        gain=fresh["paired"]["columns"]["peer_score"]
        lower,upper=(100*x for x in gain["paired_ci"])
        main_comparison=(f'<p>同一批 {fresh["valid"]} 篇上，直接判断贡献价值比用旧卡五项打分的排对率高 '
                         f'<b>{100*gain["paired_gain"]:.1f} 个百分点</b>（配对 95% 区间 {lower:+.1f} 至 {upper:+.1f}）。'
                         f'计入未取得原稿及无有效分数的全部 {fresh["attempted_source_frame"]["n"]} 篇，'
                         f'引言贡献分的排对率只能界定在 {interval(fresh["attempted_source_frame"]["logical_bounds"])}。</p>')
    status=main_name
    preview=('<p class="note" role="status">进度预览。独立扩样的正式结果仍在运行，本页当前展示已完成的先导。</p>'
             if "margin_pilot" in phases and "margin_main" not in phases and pilot_raw["technical_pass"] else "")
    sections=[]
    sections.append(f"""<header>{preview}<p class="sub">Intro Metrics Benchmark　·　2026 年 12 月 7 日</p>
<h1>论文分数能排出同届的高档稿吗？</h1>
<p class="deck">ICLR 2026 的早期评审均分，能把 {pct(early['value'])} 的 Oral–Poster 配对排对。锁定规则后让强模型只读匿名引言，{main_name}的排对率是 {pct(frac)}，95% 区间为 {interval(m['ci'])}。{verdict}</p>
<div class="metrics">{card(pct(early['value']),"会前实际评审分",f"5,351 篇 · 95% 区间 {interval(early['ci'])}")}
{card(pct(frac),"匿名引言判断",f"{status}有效 {fresh['valid']} / {fresh['n']} 篇 · 随机为 50%")}
{card(pct(historical['value']),"历史引言评分卡",f"四届 240 篇 · 95% 区间 {interval(historical['ci'])}")}</div>{main_comparison}
<p style="margin-top:14px"><strong>现在可以用同届排对率验收一个预先冻结的预测。</strong>要从许多候选中挑赢家，还要校正反复试验的机会，并在独立一届复验。</p>
<nav aria-label="报告目录"><a href="#meaning">分数含义</a><a href="#readers">匿名盲读</a><a href="#historical">跨届表现</a><a href="#power">检出力与假阳性</a><a href="#try">用自己的分数跑一次</a><a href="#files">数据与复现</a></nav></header>""")
    sections.append(f"""<section id="meaning"><h2>同届高低档各抽一篇，分数把高档稿放在前面的概率就是回测得分</h2>
<p>每对排对记 1，打平记 0.5，排反记 0。三档会议先分别算 Oral 对 Spotlight、Spotlight 对 Poster、Oral 对 Poster，再给三种比较相同权重。不同会议和年份分别计分。高分表示更能复现这届评委会的相对分档。给作者的意见是否正确、本文是否会被录用，要有对应的外部结果才能检验。</p>
<p>也可以给每次方向判断记收益。排对得 +1，排反得 −1，同分得 0。平均收益在数学上等于 <b>2 × 排对率 − 1</b>，两种记法对系统的排序完全一致。这届实际初评平均每对得 {2*early["value"]-1:+.3f}，随机给分的期望是 0。这项收益衡量预测官方分档时每对论文的平均净胜数。</p>
<p>每篇论文自己有一个输入分数。历史评分卡把研究问题、前作缺口、推进机制、证据边界和进展意义各打 0–3 分，相加得 0–15 分。新读者另打 0–100 分，回答“仅凭引言，这项贡献预计多受同行重视”。75 分是预设的“实质推进”锚点，不能解读为 75% 的 Oral 概率。评审对照使用同篇已填早期评分的算术均值。</p>
<p class="section-note">ICLR 2026 只出现 Oral 和 Poster。不同会议、期刊分区和 Findings 涉及不同的评选机制，本批没有跨分区或 Findings 的共同抽样依据。</p>
<details><summary>与之前审稿意见的 40/40 有什么关系？</summary><p>复查旧逐篇记录，直读和加 IntroIR 都是 40/40 条意见获判有用。两者也都是 32 篇确认命中关键问题、2 篇确认未命中、6 篇待裁。同篇完整意见盲选为直读胜 5 篇、加 IR 胜 6 篇、平 25 篇、待定 4 篇。旧裁判能在 12/12 对开发材料中选中关键意见，单独评分时也接受了 5/14 条次要意见。要选择哪套系统提供编辑意见，仍需这种能回到原稿核查的同篇评测。此页的展示档次回测用于验收逐篇论文分数。</p></details></section>""")
    sections.append(f'<section id="readers"><h2>强模型只读引言，{main_name}排对 {pct(frac)}</h2>'
                    '<p>先在一篇名单外稿件上跑通调用，再按事先登记的顺序取稿。每篇单开一次无工具会话，使用 gpt-6.2-astra、高推理档，只提供匿名引言正文。每次同时输出贡献预期分、旧评分卡五项分、原文短引和是否认出论文。网页与模型调用间没有传递论文 ID、分档、评审分或分类目录。</p>')
    panel=[("会前实际评审 · 全届 5,351 篇",early,"#08786f"),
           (f"会前实际评审 · 同批 {fresh['valid']} 篇",fresh["scores"]["early"],"#08786f"),
           (f"匿名引言 0–100 · {fresh['valid']} 篇",m,"#335d92"),
           (f"同轮旧卡 0–15 · {fresh['valid']} 篇",fresh["scores"]["rubric"],"#956224"),
           ("历史发表稿旧卡 · 四届 240 篇",historical,"#956224")]
    sections.append(forest(panel)+'<p class="section-note">横条是按论文、在各档内重抽样的 95% 区间。虚线 50% 表示机会水平。同一篇形成的数千个配对共用这篇论文。全届实际分档已经枚举，区间描述重新抽到不同论文时的波动。跨届变化另看不同届的实测。</p>')
    pair_count=[]
    for label,stat,_ in panel[:4]:
        if stat.get("pairs") and "higher_wins" in stat["pairs"][0]:
            p=stat["pairs"][0]
            pair_count.append([label]+[f'{p[field]:,}' for field in ("higher_wins","score_ties","lower_wins","total_pairs")])
    if pair_count:
        sections.append('<details><summary>排对率的实际分子和分母</summary>'+table(["同届输入","Oral 分高","同分（计半）","Poster 分高","总配对"],pair_count)+'</details>')
    stage_rows=[]
    for key,phase_data in phases.items():
        ps=phase_data["scores"]; counts=ps["peer_score"]["by_grade"]
        stage_rows.append([{"pilot":"第一版先导 · 未达标","main":"第一版扩样","combined":"第一版合并","repair_pilot":"修正后独立先导",
                            "repair_main":"第二版扩样","repair_combined":"第二版合并","margin_pilot":"裁边修正后独立先导",
                            "margin_main":"裁边修正后扩样（主分析）","margin_combined":"第三版合并（敏感性）"}[key],
            f'{counts["0"][0]}/{counts["0"][1]}，{counts["2"][0]}/{counts["2"][1]}',measured(ps["peer_score"]),
            measured(ps["rubric"]),measured(ps["early"]),interval(ps["peer_score"]["coverage_bounds"])])
    sections.append(table(["阶段","有效/入样 · Poster，Oral","引言贡献分","同轮旧卡","同批早期评审","缺失全算入的范围"],stage_rows))
    q=dist[phase]["peer_score"]["vs_reviewer"]["early"]
    qtext=(f'同篇引言贡献分和实际初评的 Spearman 相关为 {q["rho"]:.2f}，95% 区间 {q["ci"][0]:.2f} 至 {q["ci"][1]:.2f}（{q["n"]} 篇）。'
           if q.get("rho") is not None else "同篇相关性材料不足。")
    if phase=="margin_main":
        grade_stats=dist[phase]["peer_score"]["grades"]
        p,o=(grade_stats[g]["quantiles"] for g in ("0","2"))
        qtext=(f'Oral 引言贡献分的中位数为 {o[2]:g}，中间一半在 {o[1]:g}–{o[3]:g} 分。'
               f'Poster 的中位数为 {p[2]:g}，中间一半在 {p[1]:g}–{p[3]:g} 分。'+qtext)
    paired=fresh["paired"].get("columns",{})
    diff=""
    if isinstance(paired,dict) and "peer_score" in paired:
        v=paired["peer_score"]; diff=f'同稿贡献分相对旧卡的排对率差为 {100*v["paired_gain"]:+.1f} 个百分点，配对 95% 区间 {100*v["paired_ci"][0]:+.1f} 至 {100*v["paired_ci"][1]:+.1f}。'
    sections.append(f'<p>{qtext} 这里按展示档次分别取稿，Oral 的比例高于整届。整届按自然比例计算的相关系数可能不同。{diff} 扩样的流程验收要求至少 38/40 篇通过匿名性、工具轨迹、引文回查等检查，且两档都有有效稿。</p>')
    if phase=="margin_main":
        src=fresh["attempted_source_frame"]
        counts=fresh["scores"]["peer_score"]["by_grade"]
        sections.append(f'<p><b>这个结果适用于哪些稿件？</b>正式扩样按登记顺序尝试了 {src["n"]} 篇，核实原稿并入样的有 {counts["0"][1]} 篇 Poster 和 {counts["2"][1]} 篇 Oral，其中 {fresh["valid"]} 篇得到有效盲读分。如果把所有尝试过、但缺分的配对也算进来，真实排对率可能落在 {interval(src["logical_bounds"])}。这个范围反映缺稿可能带来的影响，前面的 95% 区间反映已打分样本的抽样波动。</p>')
    grades=[]
    for caption,counts in [("引言贡献分（0–100）",dist[phase]["peer_score"]["grades"]),
                           ("同次旧卡（0–15）",dist[phase]["rubric"]["grades"]),
                           ("全届实际早期均分",dist["ICLR 2026"]["early_reviewer"])]:
        for g,d in counts.items():
            if not d["n"]:continue
            mi,q1,median,q3,ma=d["quantiles"]
            grades.append([caption,{"0":"Poster","2":"Oral"}[g],d["n"],f'{d["mean"]:.2f}',
                           f'{median:g}',f'{q1:g}–{q3:g}',f'{mi:g}–{ma:g}'])
    sections.append('<details><summary>两档各自得多少分？</summary>'+table(["评分来源","展示档次","篇数","均值","中位数","中间一半","最小–最大"],grades)+'</details>')
    sections.append(examples(rows,phase))
    area=get("area_sensitivity.json")
    if phase in area:
        subset=area[phase]["peer_score"];control=area["early_population"]
        sections.append(f'<details><summary>只比较相同研究方向的稿件</summary><p>按决定前投稿人登记的研究方向，只保留同方向的 Oral–Poster 配对。这项补充分析中，初评排对 {measured(control)}，覆盖 {control["n_common"]}/{control["n_input"]} 篇。{main_name}引言贡献分排对 {measured(subset)}，覆盖 {subset["n_common"]}/{subset["n_input"]} 篇。各方向按可比较配对数加权，区间在“方向 × 档次”内按论文重抽样。某方向只有一个档次时无法比较。</p></details>')
    phase_names={"pilot":"第一次先导","main":"第一版扩样","repair_pilot":"第二次先导","repair_main":"第二版扩样",
                 "margin_pilot":"第三次先导","margin_main":"独立扩样"}
    meta_rows=[];returns=[];source_rows=[]
    for k in phase_names:
        if k not in phases:continue
        s=phases[k]; source=get(f"{k}_sources.json");audit=get(f"{k}_input_audit.json"); ledger=get(f"{k}_readings.json")
        returns.extend(ledger["rows"])
        meta_rows.append([phase_names[k],s["n"],len(audit["excluded"]),len(ledger["rows"]),s["recognized"],s["unusable"],s["quote_failure"],s["valid"]])
        rejected=[r for r in source["attempts"] if r["status"]!="ok"]
        oversize=sum(any(a.get("error")=="oversized member" for a in r["attempts"]) for r in rejected)
        frame=s["attempted_source_frame"];den=frame["attempted_by_grade"]
        source_rows.append([phase_names[k],f'{den.get("0",0)}，{den.get("2",0)}',s["n"],len(rejected),oversize,
                            sum(any(a.get("error") and a["error"]!="oversized member" for a in r["attempts"]) for r in rejected),
                            interval(frame["logical_bounds"])])
    sections.append(table(["批次","入样","输入隔离","收到实际答卷","自报认出","自报不可用","短引未通过","有效"],meta_rows))
    if phase=="margin_main":
        selected=get("margin_main_readings.json")
        grounded=sum(r["grounded"] for r in selected["rows"])
        sections.append(f'<p>正式扩样的 {len(selected["rows"])} 篇都收到了答卷，{grounded} 条短引逐字匹配送评引言。按冻结规则，{fresh["recognized"]} 篇因模型自报认出论文、{fresh["unusable"]} 篇因模型自报材料不可用而缺分。这些原答仍能逐篇查看。</p>')
    tokens={k:sum((r["usage"].get(k) or 0) for r in returns) for k in ["input_tokens","output_tokens","reasoning_output_tokens"]}
    sections.append(f'<details><summary>调用次数与模型设置</summary><p>共登记 {reads["registered_eligible"]} 篇不同的实验稿，收回 {len(returns)} 份模型答卷。客户端为 codex-cli 0.172.0，每篇一次独立会话，gpt-6.2-astra、高推理档和相同的结构化答卷。未另设温度、模型随机种子或生成长度上限。模型计量合计输入 {tokens["input_tokens"]:,} tokens、输出 {tokens["output_tokens"]:,} tokens，其中服务记录的推理输出为 {tokens["reasoning_output_tokens"]:,} tokens。此表只计实验答卷。原稿抓取、技术复核及名单外测试另计。</p></details>')
    sections.append('<p>第一版 35/40，未达预登记的 38/40。两篇全文标题在引言中重现，送评前隔离。一篇表中的“2”被误认成第二节标题，读者标记材料不可用。另两篇各有可查原句，一篇因 PDF 断词未匹配，一篇给出 19 词，超过 18 词上限。这五篇仍保留在第一版分母。</p>')
    if "repair_pilot" in phases:
        rp=phases["repair_pilot"];submitted=get("repair_pilot_readings.json")
        gate="达到" if submitted["technical_pass"] else "未达到"
        sections.append(f'<p>经授权另行冻结后，新流程按原页的位置和字号辨认章节，遮去引言里重复的标题并整理断行，再提示读者优先引用 6–12 词。模型、评分目标、正式短引上限及 95% 门槛相同。第二次先导全部换稿，{rp["valid"]}/{rp["n"]} 有效，{gate}扩样条件。</p>')
    if (OUT/"quote_audit.json").exists():
        qa=get("quote_audit.json")
        sections.append(f'<p>第二次先导的四条失配都能在原 PDF 第 2 页逐字找到。原稿页边的 058、065、070、089 被裁成两位数字，夹进了送评文字。按收到的输入严格核查为 36/40。按原页正文回读为 {qa["physical_grounded"]}/40，四十篇原答全数计入的事后排对率为 {measured(qa["posthoc_ranking"]["peer_score"])}。模型的原答和已冻结的验收记录均予保留。{link("quote_audit.json","四处错位的原页坐标、原答与数字")}</p>')
        if (OUT/"margin_evidence.png").exists():
            png=base64.b64encode((OUT/"margin_evidence.png").read_bytes()).decode()
            sections.append(f'<details><summary>查看四篇原 PDF 的行号与原句</summary><img style="width:100%;height:auto" alt="四篇匿名稿第二页，页边浅灰数字和正文引文清晰分开" src="data:image/png;base64,{png}"></details>')
    if "margin_pilot" in phases:
        mp=phases["margin_pilot"];sg=get("margin_pilot_readings.json");gate="达到" if sg["technical_pass"] else "未达到"
        numbers=sum(v["body_numeric_tokens_checked"] for v in get("quote_audit.json")["checks"])
        sections.append(f'<p>第三次先导逐页定位完整的行号列，在送评前切除页边。用上一批原页验证时，主文本区域 {numbers:,} 个含数字的词都位于裁边线内侧。随后在全新稿上执行同一逐字检查，第三次先导 {mp["valid"]}/{mp["n"]}，{gate} 38/40 门槛。</p>')
    routes=[]
    for entry,s in reads["source_sensitivity"].items():
        run,k=entry.split(" | ",1)
        tag="11 月 12 日附件指纹吻合" if k.startswith("Nov12") else ("11 月 17 日匿名存档" if k.startswith("Nov17") else "12 月 16/24 日匿名存档")
        routes.append([phase_names[run]+" · "+tag,s["n"],s.get("valid","—"),measured(s["scores"]["peer_score"]) if "scores" in s else "只有一档"])
    exact=reads["exact_nov12"]
    sections.append('<details><summary>原稿如何认定，哪些论文进入了样本？</summary>'
        '<p>按届内档次和论坛 ID 的冻结哈希抽取。11 月档案偏向强化学习、多模态与 3D。12 月两套互补档案合取后，目录能对应 5,127 篇 Poster 中的 5,123 篇、224 篇 Oral 中的 223 篇。目录命中还须通过匿名首页、唯一标题、引言边界和输入检查。找不到合格稿件时依登记顺序继续，缺覆盖的主题仍可能不同。</p>'
        +table(["阶段","尝试 · Poster，Oral","锁入名单","来源未通过","其中遇到文件大小限制","其中遇到其他读取错误","连未取得原稿也计入的范围"],source_rows)
        +'<p>最后一列把此次实际按顺序尝试过的论文都计入，让无法打分的配对从全排错到全排对，得到逻辑范围。单一 ZIP 成员的实现上限为压缩后 35 MiB、展开后 48 MiB。超过大小上限而未取得其他合格版本的论文，有档案也会被排除。逐篇清单保留每个来源。不同阶段可能重复尝试先前只查过目录的论文，锁入实验名单的稿件均不重复。</p>'
        +table(["时间证据","进入样本","有效","排序及 95% 区间"],routes)
        +f'<p>所用稿件已在会议决定前公开存档。{exact} 篇的文件字节还与 2025 年 11 月 12 日的附件定位值直接吻合。其他稿件有独立的会前存档和同篇身份依据，无法证明内容与初投时逐字相同。读者在结果公开后运行，自报未认出也无法排除训练记忆。只提供引言文字，图表像素与正文没有交给读者。</p></details></section>')
    sections.append(f'<section id="historical"><h2>四届旧评分卡平均排对 {pct(historical["value"])}，区间包含 50%</h2>'
        '<p>恢复原始评分档案后，核对了两位历史模型读者的五项分、总分和事先指定的主读者。图中是各届各档等量取样的四届录用论文，每个数字是实际篇数。历史原稿包含发表版本。</p>')
    history_scores=[r["intro"] for r in rows if r["edition"] in hist_eds]
    sections.append(f'<p>历史主读者给了 {history_scores.count(15)}/{len(history_scores)} 篇满分，{sum(v>=14 for v in history_scores)}/{len(history_scores)} 篇至少 14 分。实际范围是 {min(history_scores)}–{max(history_scores)} 分。把半数以上论文放到同一个最高分，直接减少了可用于区分的配对。</p>')
    sections.append(hists(rows,hist_eds))
    hist_rows=[]
    for ed,v in E.items():
        if "intro" not in v:continue
        corr=dist[ed]["historical_intro"]["vs_reviewer"]["early"]
        corrtext=(f'{corr["rho"]:.2f}（{corr["ci"][0]:.2f} 至 {corr["ci"][1]:.2f}）' if corr.get("rho") is not None else "暂无早期快照")
        hist_rows.append([ed+(" · 开发" if ed=="ICLR 2023" else ""),str(v["intro"]["n"]),measured(v["intro"]),
            measured(v["early"]),measured(v["final"]),corrtext])
    sections.append(table(["会议届","篇数","主读者旧卡","早期评审均分","归档评审均分","旧卡与早期评审的相关"],hist_rows))
    prov=get("early_provenance.json")["2024"]["separately_timestamped_snapshot"]
    sections.append(f'<p class="section-note">ICLR 2025 和 2026 的逐项评分已经与决定前的公开 Git 文件逐篇比对。2024 表列的 11 月 10 日快照在拆库后留下的公开时间戳晚于决定。另取可证在 2023 年 11 月 11 日已公开的版本，60 篇中 {prov["identical"]} 篇的逐项评分完全相同，排对 {measured(prov["ranking"])}。{link("early_provenance.json","原始时间证据与独立核算")}</p>')
    stage_rows=[]
    for ed in hist_eds:
        v=E[ed]["intro"]
        stage_rows.append([ed]+[pct(next(p["value"] for p in v["pairs"] if p["low"]==lo and p["high"]==hi))
                               for lo,hi in [(0,1),(1,2),(0,2)]])
    sections.append('<details><summary>相邻档次、第二位读者及缺失记录</summary>'+table(["会议届 · 每档 20 篇","Spotlight 对 Poster","Oral 对 Spotlight","Oral 对 Poster"],stage_rows)
        +f'<p>四届换第二位读者为 {measured(h["second"])}，两位取平均为 {measured(h["both"])}。ICLR 2023 的三档是 Top 5%、Top 25% 和 Poster，另计开发参照。该届归档评审中 105/120 篇有可解析数字。NeurIPS 2025 这 60 篇找不到指定官方评分字段。初评按真实非零评分取均值，归档评审可能经历讨论或更新。四届只对已选定的会议年份取等权均值。区间未包含换届的不确定性。</p></details></section>')
    sections.append(f'<section id="power"><h2>全届规模可检出 55% 的单个信号，同时挑 100 个时，约需 59%</h2>'
        f'<p>把完全随机的连续分数当作 100 个候选，对同届论文做了 {full["null_families"]:,} 轮独立检验。逐个使用 5% 门槛，{full["false_family_single"]:,}/{full["null_families"]:,} 轮至少报出一个假赢家。对全部候选校正后为 {full["false_family_corrected"]}/{full["null_families"]:,}。把噪声冠军拿到独立一届，排对率中位数由 {pct(full["median_noise_winner"])} 回到 {pct(full["median_noise_on_external"])}。</p>')
    sections.append(power_bars(full,cn["alt_replicates"])+'<p class="section-note">前两行是全部候选都无效时，一轮里至少误报一个的次数。后两行是指定的真实 55% 信号越过单列或百列门槛的次数。模拟使用本届真实档次篇数。</p>')
    sections.append(f'<p class="section-note">在独立噪声试验中，校正后的整组误报率为 {pct(full["false_family_corrected"]/full["null_families"])}，二项 Wilson 95% 区间为 {interval(wilson(full["false_family_corrected"],full["null_families"]))}。</p>')
    power_rows=[]
    for key,s in design.items():
        tag={"three_20":"三档各 20 篇","three_40":"三档各 40 篇","three_80":"三档各 80 篇","ICLR_2026":"2026 全届 5,127 + 224 篇",
             "pilot_actual":"第一版先导","repair_pilot_actual":"第二次先导","repair_main_actual":"第二版扩样",
             "margin_pilot_actual":"第三次先导","margin_main_actual":"正式扩样"}.get(key,key)
        if key.endswith("_actual"):tag+=" · "+" + ".join(map(str,s["sizes"]))+" 篇"
        power_rows.append([tag]+[pct(s["power"][t][mode]) for t,mode in [("0.55","single"),("0.55","family"),("0.60","single"),("0.60","family")]]
            +[pct(v) if v is not None else "高于测试上限 70%" for v in s["minimum_on_grid"].values()])
    sections.append(table(["规模与档次","真实 55% · 单个","55% · 百选","真实 60% · 单个","60% · 百选","八成把握 · 单个","八成把握 · 百选"],power_rows))
    sample_power=design.get(phase+"_actual")
    if sample_power:
        sections.append(f'<p><b>本次盲读的分辨率取决于实际打到分的 {fresh["valid"]} 篇。</b>按本批两档篇数模拟，单个真实 55% 的信号能被检出的概率是 {pct(sample_power["power"]["0.55"]["single"])}，真实 60% 时为 {pct(sample_power["power"]["0.60"]["single"])}。为全届 5,351 篇都提交分数时，对应概率才是 {pct(full["power"]["0.55"]["single"])} 和 {pct(full["power"]["0.60"]["single"])}。</p>')
    sections.append(f'<p>在全届模拟里，一个纯噪声分数的观测排对率要超过 {pct(full["one"])} 才越过单侧 5% 门槛。100 个里挑最好的，要超过 {pct(full["family"])}。上表给出在重复抽样中有八成机会越过相应门槛所需的真实水平。正式提交按实际分数及其并列重新做置换检验。</p>')
    ep=get("empirical_power.json")["designs"]["full"]["power"]
    sections.append(f'<p>换成评审实际使用的离散分值，保留所有并列，再把 Oral 的分布逐步稀释为 Poster 的分布，可以构造已知强弱的信号。全届规模下，真实排对率为 55% 时检出 {ep["0.55"]["hits"]:,}/10,000 次，60% 时检出 {ep["0.60"]["hits"]:,}/10,000 次。没有信号时误报 {ep["0.50"]["hits"]}/10,000 次。这里检验一个事先指定的分数。</p>')
    sections.append('<p>为什么盲读要按档各取一半？两档分数连续且没有信号时，若两档分别有 H 和 L 篇，排对率的标准差为 √[(H+L+1)/(12HL)]。固定能读的篇数时，两档等量能把这个误差降到最低。2026 届随机抽 400 篇预计只抽到约 17 篇 Oral。分层抽取能用同一份额度看见更小的差异。整届都用上后，继续增加低档稿的收益会受仅 224 篇 Oral 的限制。</p>')
    sections.append('<p class="section-note">表内是检出概率。每个效应点模拟 8,000 次，门槛用另 100,000 次无信号试验校准。假设各档连续正态、同方差，百选这里假设候选独立，表中最低效应是有限网格上的值。真实候选的相关性、分数并列和选择过程会影响检出力。命令行支持在同一份置换里保留各列的相关性。</p></section>')
    sections.append('<section id="try"><h2>在本地用自己的论文分数跑一次</h2><p>选定一届，载入已归档的实际评审对照，或放入已冻结的逐篇预测。文件只在浏览器内读取。正式区间、显著性和多个候选的共同检验见复现命令。</p>'
        '<div class="box"><div class="tool"><label>同一会议届<select id="edition">'+''.join(f'<option{" selected" if e=="ICLR 2026" else ""}>{e}</option>' for e in E)+'</select></label>'
        '<button id="example" type="button">载入该届早期评审分</button><label class="file">读取本届预测 JSONL<input id="prediction-file" type="file" accept=".jsonl,.txt,application/json"></label></div>'
        '<output id="score-result" aria-live="polite">每行填写一个论坛 ID 和一个有限数值。缺稿继续保留在覆盖范围里。</output></div></section>')
    sections.append('<section id="files"><h2>可以据此作什么决定</h2>'
        '<p>可以把“预测同届同行分档”作为清楚、可复算的外部目标。评审初评在 ICLR 连续三届都能排出高档稿。2026 年主席团说明曾把评审分恢复到答辩前状态，初评直接参与后续决策，这组结果验证的是本届评选机制对已知相关输入有反应。'
        +link("https://blog.iclr.cc/2026/03/31/a-retrospective-on-the-iclr-2026-review-process/","ICLR 主席团复盘")+'</p>'
        +f'<p>对只靠引言的打分，{verdict} 历史读者评分集中且各档重叠。未来若用此回测验收一个候选，应在结果未知时冻结分数、论文范围、方向及候选总数，在独立一届报告增益、分档覆盖与区间。当前公开届可作回顾基准。要把分数解释为可迁移的论文质量、审稿意见优劣或改稿收益，还缺相应的独立观察。</p>')
    paths=[("registration.json","主登记"),("reader_registration.json","盲读规则"),("source_supplement.json","原稿范围补充"),("reader_repair.json","第二次先导预登记"),("margin_registration.json","第三次先导与扩样预登记"),("historical_rubric.txt","旧评分卡原文"),
           ("papers.jsonl","外部结果与评审逐篇表"),("sources.json","数据来源与指纹"),("early_provenance.json","会前初评时间证据"),("catalog_coverage.json","匿名稿档案覆盖"),("results.json","同届与跨届统计"),("controls.json","检出力与假阳性"),("empirical_power.json","真实分数分布下的检出力"),
           ("distributions.json","逐档分布及相关"),("area_sensitivity.json","同方向配对复算"),("reader_results.json","盲读统计"),("reader_forecasts.jsonl","盲读逐篇可提交分数")]
    for k in phase_names:
        if k in phases:
            paths.extend([(f"{k}_sources.json",phase_names[k]+"稿件与缺件"),(f"{k}_input_audit.json",phase_names[k]+"匿名检查"),(f"{k}_readings.json",phase_names[k]+"原始答卷与短引")])
    paths.append(("reproduce.md","最短复现命令"))
    sections.append('<p class="links">'+'　·　'.join(link(url,title) for url,title in paths)+'</p>'
        '<p class="section-note">基线 36eecc6。登记 6bd4d63，盲读规则 a5e6c51，实际提示词 8648290，原稿补充 1a06730，第二次先导 79709e1，第三次先导与扩样规则 2827b38。最终入样名单及输入指纹在正式调用前保存于 f379430。历史 70 篇留出和 600 篇正式测试继续封存。</p></section>')
    slim=[[r["id"],r["edition"],r["grade"],int(r["status"]=="included"),fmean(r["early"]) if r["early"] else None] for r in rows]
    doc=('''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"><title>同届论文分档回测 · Intro Metrics Benchmark</title><style>'''
         +(HERE/"report.css").read_text()+'</style></head><body><main>'+''.join(sections)
         +'</main><script type="application/json" id="embedded-papers">'+json.dumps(slim,separators=(",",":")).replace("<","\\u003c")
         +'</script><script>'+(HERE/"scorer.js").read_text()+'</script></body></html>\n')
    (OUT/"report.html").write_text(doc)
    print(OUT/"report.html")


if __name__=="__main__":
    main()
