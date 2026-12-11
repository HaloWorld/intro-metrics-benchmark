"""Render the audit tables from the offline result, without external assets."""
from collections import Counter

from .history import ARMS

NAMES = {"numbered":"编号引言 V1","direct":"引言直读","black":"全文直读","audit":"正文四轴加总","verify":"核证后综合分"}
TYPES = ("method","theory","empirical","resource","unclear")
TIERS = ("Oral","Spotlight","Poster","Reject")
POOL_NAMES = {
    "historical_sources":"全部历史送审原件","raw_source_with_two":"原件且登记至少两票",
    "source_bound_with_two":"原件且至少两票可绑定稿件版本",
    "nonconfirmation_sources":"扣除旧 confirmation 的原件","discovery":"discovery","screen":"screen",
    "confirmation":"confirmation","reserve":"reserve","old_strict_fulltext":"早期更严的全文包",
    "cleared_fulltext":"通过主文核验","cleared_with_two":"通过主文核验且可配人评",
    "locked_fulltext":"历史实际送评","common_scored":"六线共同有效",
    "common_scored_with_two":"六线有效且可配人评",
}


def table(headers, records):
    lines = [headers, ["---"]*len(headers), *records]
    return "\n".join("| " + " | ".join(str(x).replace("|","\\|") for x in row) + " |" for row in lines)


def metric(value, pct=False):
    x, ci = value["value"], value["ci95"]
    if x is None:
        return "—"
    fmt = (lambda n:f"{100*n:.1f}") if pct else (lambda n:f"{n:.3f}")
    return f"{fmt(x)} [{fmt(ci[0])}, {fmt(ci[1])}]" if ci else fmt(x)


def count_rate(p):
    if not p["denominator"]:
        return "—"
    return f"{p['count']}/{p['denominator']} ({100*p['fraction']:.1f}%)"


def cell(row, keys):
    return " / ".join(str(row.get(k,0)) for k in keys)


def link(title, url):
    return f"[{title}]({url})"


def render(s):
    h, g, pools = s["historical_scores"],s["engineering"],s["pools"]
    human, src = s["human"],s["retrieval"]["official_sources"]
    common = h["common"]
    pooled = common["pooled_within_edition"]
    ready = pools["cleared_with_two"]
    bound_human = s["human_version_bound"]
    base = bound_human["cleared_with_two"]["pooled_within_edition"]
    blocks = []
    add = blocks.append
    add("# 全文评价 Stage 0 · 数据、基线与成本")
    add(f"**{ready['n']} 篇同时具备已核验匿名主文、真实档次、至少两位同版本早评和可定位截止时间。** "
        f"它们全部来自旧 screen。总池有 {pools['raw_source_with_two']['n']:,} 篇历史原件带至少两票，"
        f"其中 {pools['source_bound_with_two']['n']:,} 篇的原件与至少两票能绑定到同一送审版本。扩大到其余稿件前，还需要逐篇核验正文、图表与身份线索。")
    add(f"**现有全文评分没有显示出相对编号引言 V1 的排序增益。** 在同一批 {pooled['n']} 篇上，"
        f"全文直读对早评均分的 ρ 为 {pooled['arms']['black']['rho_mean']['value']:.3f}，V1 为 {pooled['arms']['numbered']['rho_mean']['value']:.3f}。"
        f"人类两两相关在上述 {ready['n']} 篇上为 {metric(base['pair_rho'])}。相关受抽样和入组条件影响。")
    add("新增模型请求、付费调用和支出均为 0。只查阅了公开方法与日期文档，未向外部传输题名、摘要、稿件或回执。"
        "T 集只核实目录和已发布清单存在，未枚举其文件。\u0060local/benchmark-pdfs\u0060 指向该集的 verified-pdfs。"
        "历史 confirmation 是本次指名的 200 篇旧引言对照，单独列出。")
    add("## 1　全文来源与代表性")
    add(table(["来源或子集","篇","≥2 票","∩ screen","∩ confirmation","Oral / Spotlight / Poster / 拒","方法 / 理论 / 实证 / 资源 / 待定"],
              [(POOL_NAMES[k],r["n"],r["at_least_two"],r["screen_intersection"],r["confirmation_intersection"],
                cell(r["tier"],TIERS),cell(r["type"],TYPES)) for k in POOL_NAMES for r in [pools[k]]]))
    cp = pools["historical_sources"]
    add(f"release 的 {cp['n']:,} 个稿件族各保留一篇。原版 PDF {cp['carrier']['native_pdf']} 篇、"
        f"同期全文转录 {cp['carrier']['transcript']} 篇、初版 Markdown 和 TeX 双载体 {cp['carrier']['initial_md_tex']} 篇，"
        f"均核回登记指纹。{cp['type']['unclear']} 篇原分类待定，主要贡献没有重新推断。"
        "同一份稿件在各子集中可重复出现。独立论文数按历史稿件族计算，screen 和 confirmation 身份交集为零。")
    add("**同时具备四项条件的论文**")
    add(f"这 {ready['n']} 篇中，{ready['carrier']['native_pdf']} 篇有原生投稿 PDF，"
        f"{ready['carrier']['initial_md_tex']} 篇可追至初版 Markdown 和 TeX 双载体，{ready['carrier']['transcript']} 篇是有时间证据的正文转录。"
        "精确复现只收原生 PDF 的服务时，这三类载体应分别报告。")
    cells = {}
    for r in ready["cells"]:
        key = r["edition"],r["tier"]
        cells.setdefault(key,Counter())[r["type"]] += r["n"]
    add(table(["届次","真实档次","方法","理论","实证","资源","篇数"],
              [[ed,t,*[cs[k] for k in TYPES[:4]],sum(cs.values())]
               for (ed,t),cs in sorted(cells.items(),key=lambda item:(item[0][0],TIERS.index(item[0][1])))]))
    add("每篇的盲号、载体、届次、档次、稿型、早评分、截止时间和主文核验状态见 "
        "\u0060summary.json → paper_inventory\u0060。选 \u0060meets_four_conditions_strict=true\u0060 就是上述名单。"
        "各子集的完整四维交叉篇数在 \u0060pools → 子集 → cells\u0060，未出现的组合为 0。"
        "这份含结果的本地统计索引应与未来读者的稿件输入隔离。")
    add("旧的完整附件口径留下 19 篇，其中 18 篇有两票。121 篇采用后续已登记的主文口径，允许缺外部补充，但要求核心图表、公式和身份核验通过。"
        "其余未被历史主文核验过的稿件保留待核状态。[历史库存说明](../history-text-v2/release/report.md) · [主文逐篇准入](../v3-maintext/final-intake.jsonl.gz)")
    all_papers=s["paper_inventory"]
    add(table(["届次","原件篇数","录用 / 拒","核过主文","核过主文且 ≥2 票","全文投稿截断（UTC）"],
              [[ed,len(rr),f"{sum(x['tier']!='Reject' for x in rr)} / {sum(x['tier']=='Reject' for x in rr)}",
                sum(x["fulltext_gate"]=="cleared" for x in rr),sum(x["meets_four_conditions_strict"] for x in rr),
                link(d["strict_before_utc"],d["evidence"])]
               for ed,d in s["retrieval"]["cutoffs"].items() for rr in [[x for x in all_papers if x["edition"]==ed]]]))
    add("截断使用主会全文截止。AoE 日期按 UTC−12 的 23:59 转换，严格早于所列分钟，舍去边界分钟的不确定秒数。"
        "有可信的更早提交时间时可再取两者的较早值。原件由固定 PDF 指针或初版归档成员绑定，公开记录没有审稿人打开文件的日志。"
        "两场 2022 会议在此只有录用。ICLR 2024 的历史池只有一篇录用，当前核过主文的样本没有该届。")
    other=s["other_sources"]
    add(table(["材料","核对结果及可用范围"],[
        ["history-text-v2 / history-expand",f"旧表 {other['history_expand_native']['n']} 份原 PDF，按届次和论坛号有 {other['history_expand_native']['also_in_inventory']} 篇已在本盘点内。以更新后的版本与去重登记为准。"],
        ["v3-screen",f"同一 screen 的早期核验留下 {pools['old_strict_fulltext']['n']} 份全文包。{other['v3_screen_material_audit_replies']} 份材料检查回答不含科研排序分。"],
        ["v3-maintext",f"200 篇进入重核，143 篇通过，116 篇同时有旧引言两种有效分及早评并实际送评。历史核验允许缺外部补充，关键正文图表须可核。"],
        ["sol-v2-study-release","两组各 200 篇的单票记录及引言读法在此。direct 为引言直读，numbered 为同期编号 V1，black 对应另一次全文直读。"],
        ["pdfs / seed120",f"{other['legacy_pdfs']['registered_n']} 份旧校准 PDF 已核哈希，配套旧读者是模拟评审。CCF 开发 PDF {other['ccf_dev']['pdf_files']} 篇，未证明所存稿与同版真实早评配套。CCF 标签描述会议档次。"],
        ["historical400 / corpus-historical400",f"登记了 {other['historical400']['verified_intro_manuscripts']} 份送审引言，其中 {other['historical400']['also_in_inventory']} 篇已在总池。旧句段核查、评语索引未另外证明一套可纳入的匿名全文和同版早评分。"],
        ["Stage 5 旧回执","旧正文核验输出某句话的证据或严重度，评价单位是句子，没有登记论文总分。"],
        ["benchmark-pdfs / test600-work","排除符号链接及目标目录。未从 T 取得论文数、标签分布或重合统计。"],
    ]))
    add("## 2　同批人类早评参照")
    add(f"从五份带指纹的原始快照重取 {s['numeric_join']['matched_notes']:,}/{s['numeric_join']['registered_notes']:,} 个总体评分。"
        "逐条匹配论坛、正式审稿身份、评语 ID、修改时间和评语正文指纹，排除答辩后版本。screen 和 confirmation 另与历史逐票回执交叉核对。"
        "同篇评分者去重。单票稿可计算均分和录拒 AUC，不能计算两两或分半相关。")
    add(f"为防止把之后才可证明的正文版本配到更早的评语，主表对单靠日期核验的转录另做逐票筛查。"
        f"只保留创建时间严格晚于该固定 PDF 指针见证时间的评分，其他载体沿用明确登记的原版。全池有 {s['numeric_join']['source_bound_notes']:,} 票符合。"
        f"核过主文且可配人评的 {ready['n']} 篇共登记 {ready['reviews']} 票，保留 {ready['source_bound_reviews']} 票，"
        f"{ready['all_votes_source_bound']} 篇可保留全部评分。时间顺序无法证明的票仍然是真实早评，在忠实复算旧试验时另行保留。")
    add("每篇等权。两两 ρ 枚举一篇内所有不同评分者，两个方向等权。分半 ρ 枚举所有人数尽量相等、互不重叠的二分，比较两半均分，奇数票保留两种方向。两者均对该抽样分布取并列中秩。"
        "审稿人代号通常仅在一篇内有效，估计的是随机两位审稿人对同篇的吻合程度。人类均分参与录用决定，因此其 AUC 天然有信息优势。")
    for key,title in (("cleared_with_two","可配人评的核验全文，只计版本可绑定的评分"),("historical_sources","有送审原件的历史池，只计版本可绑定的评分")):
        add("**"+title+"**")
        hh = bound_human[key]
        add(table(["届次","可算均分 / 两两的篇数","不重复审稿人对","两两 ρ [95%]","分半 ρ [95%]","同届录拒对","均分 AUC % [95%]"],
            [[ed,f"{r['n_mean']} / {r['n_pair']}",r["unordered_reviewer_pairs"],metric(r["pair_rho"]),
              metric(r["split_half_rho"]),r["decision_pairs"],metric(r["mean_auc"],True)]
             for ed,r in list(hh["editions"].items())+[("届内合并",hh["pooled_within_edition"])]]))
    add(table(["沿用历史登记的全部早评","篇数 / 有人评对","两两 ρ","分半 ρ","均分 AUC %"],
        [[POOL_NAMES[k],f"{r['n_mean']} / {r['n_pair']}",metric(r["pair_rho"]),metric(r["split_half_rho"]),metric(r["mean_auc"],True)]
         for k in ("historical_sources","nonconfirmation_sources","discovery","screen","confirmation","reserve","cleared_fulltext","cleared_with_two","locked_fulltext","common_scored")
         for r in [human[k]["pooled_within_edition"]]]))
    add("ρ 先按届分别计算，再按可用论文数加权。AUC 在同一届逐一比较录用稿与拒稿，平局计半，再按可比对数合并。"
        "单一档次的届次显示 —。95% 区间以论文为单位，在届次×原始档次内有放回重抽 1,999 次，每次重算秩，保留同篇各票和各录拒对之间的依赖。"
        "个别小届完全分离可产生 [100, 100] 的样本自助区间，不能外推到整届。审稿人对应度受录拒和稿型取样影响，只能作为本批参照。"
        "审稿人每对等权的敏感性结果见 JSON 的 equal_reviewer_pair_rho。")
    add("## 3　历史全文成绩与同篇引言对照")
    add(f"原答与每批回执、请求指纹及冻结预测逐一核对。再从原答取直读分、四轴分项和综合分，重算后复核旧报告点估计。"
        f"主表要求五项模型分数和人类均分六项均有效，共 {pooled['n']}/{h['locked_n']} 篇。"
        f"其中 {sum(r['n'] for r in common['editions'].values() if r['decision_pairs'])} 篇贡献 {pooled['decision_pairs']} 对同届录拒比较。"
        "四轴加总与核证后综合分来自同一核证回答。该试验有编号主文和配图，没有外部检索。")
    add(table(["读法","对人均分 ρ [95%]","对一位人评 ρ [95%]","同届录拒 AUC % [95%]","本读法缺测 / 116"],
        [[NAMES[a],metric(m["rho_mean"]),metric(m["rho_one_reviewer"]),metric(m["auc"],True),count_rate(h["per_arm"][a]["missing"])]
         for a in ARMS for m in [pooled["arms"][a]]]))
    add(table(["较编号引言 V1 的同篇差","Δρ 对人均分 [95%]","ΔAUC 百分点 [95%]"],
        [[NAMES[a],metric(d["rho_mean"]),metric(d["auc"],True)] for a in ("black","audit","verify") for d in [pooled["delta_vs_v1"][a]]]))
    add("**各届共同有效稿**")
    add(table(["届次","篇数（录 / 拒）","读法","对人均分 ρ [95%]","同届录拒 AUC % [95%]"],
        [[ed,f"{r['n']} ({r['accept']} / {r['reject']})",NAMES[a],metric(r["arms"][a]["rho_mean"]),metric(r["arms"][a]["auc"],True)]
         for ed,r in common["editions"].items() for a in ARMS]))
    add("各读法单独有效稿、与 V1 在各自有效稿上的配对差、每届缺测与区间均在 \u0060historical_scores.per_arm\u0060。"
        "全文直读有 3 篇认出弃权，核证两分各有 2 篇认出、1 篇证据或分值未通过。按整个 screen 计，"
        "还有 84/200 篇未进科研评分，其中 57 篇未过主文门槛、27 篇通过但旧分不齐。"
        "历史有效数以当时锁定的证据规则判定，未对缺测填入零分。")
    timed = h["common_version_bound"]["pooled_within_edition"]
    add(f"沿用同一批历史模型回执，改用版本有时间证据的逐票均分，{timed['n']} 篇上的全文直读 ρ 为 "
        f"{metric(timed['arms']['black']['rho_mean'])}，编号 V1 为 {metric(timed['arms']['numbered']['rho_mean'])}。"
        "各届及其他读法见 JSON 的 common_version_bound。")
    shared = h["common_multi_version_bound"]["pooled_within_edition"]
    people = bound_human["common_scored_with_two"]["pooled_within_edition"]
    add(f"若模型和人对人也要求完全同篇、至少两票可绑定版本，只余 {shared['n']} 篇。人对人 ρ 为 {metric(people['pair_rho'])}，"
        f"全文直读对单人 ρ 为 {metric(shared['arms']['black']['rho_one_reviewer'])}，"
        f"编号 V1 对单人 ρ 为 {metric(shared['arms']['numbered']['rho_one_reviewer'])}。"
        "[锁定样本](../v3-maintext/lock.json) · [历史预测指纹](../v3-maintext/prediction-lock.json) · [同期引言协议](../sol-v2-study-release/protocol.md)")
    add("**分数集中程度与实测用量**")
    add(table(["读法（共同有效稿）","实际最小–最大","P25 / 中位数 / P75","不同分值数","最常见分值占比"],
        [[NAMES[a],f"{d['min']:g}–{d['max']:g}",f"{d['p25']:g} / {d['median']:g} / {d['p75']:g}",d["distinct"],f"{100*d['modal_share']:.1f}%"]
         for a in ARMS for d in [h["per_arm"][a]["common_distribution"]]]))
    add(table(["历史模块（每篇）","输入 tokens 均值 / P90","输出 tokens 均值 / P90"],
        [[label,*[f"{u[k]['mean']:,.0f} / {u[k]['p90']:,.0f}" for k in ("input_tokens","output_tokens")]]
         for a,label in (("numbered","编号引言 V1"),("direct","引言直读"),("black","全文直读（含图）"),("claims","提取主张"),
                         ("verify","正文核证（一次返回两分）"),("claims_plus_verify","提取主张 + 正文核证")) for u in [h["usage"][a]]]))
    add(table(["V3 有效核证按轴","重大缺口","轻微限制","未见重大问题"],
              [[a,cs.get("serious_or_fatal_gap",0),cs.get("minor_limitation",0),cs.get("no_major_issue",0)] for a,cs in h["valid_audit_levels"].items()]))
    add("四轴总分上限 16，本批四分位间距只跨 2 分。逐个分值的频数和比例区间、各模块逐篇实测 tokens、均值与 P90 的自助区间均在 JSON。"
        "历史分数沿用原刻度，没有重标成 1–10。当前产品 risks 只输出条件性风险，没有论文级标量，不能直接计算其 ρ 或 AUC。")
    runs = g["product_single_manuscript_runs"]
    levels = Counter()
    for r in runs.values():
        for freq in r["levels"].values():
            levels.update(freq)
    add(f"找到当前产品格式的 4 份同一作者稿 PDF/TeX 工程回执，"
        f"{sum(r['ready'] for r in runs.values())} 份交付正文结果，1 份因正文短引定位失败暂缺。"
        f"已交付发现按级别为 clear {levels['clear']}、minor {levels['minor']}、high {levels['high']}、external {levels['external']}，"
        "同稿重复观察不能估计论文总体分布。另 3 份产品样板通过 response_id 查实复用了 V3 回执并整理中文发现，未计作新样本。")
    add("## 4　提取、引证与单篇预算")
    texts = [("已核验历史主文 B 编号文字",g["archive_text"]),("当前产品可读且已过历史主文核验",g["product_ready_text"])]
    add(table(["输入边界","篇","字符均值 / P90","tokens 均值 / P90","含 [URL]","含 [redacted]"],
        [[name,r["n"],*[f"{r[k]['mean']:,.0f} / {r[k]['p90']:,.0f}" for k in ("chars","tokens")],
          count_rate(r["markers"]["URL"]["manuscripts"]),count_rate(r["markers"]["redacted"]["manuscripts"])] for name,r in texts]))
    add("历史文字按原读者实际的 B 编号和分隔符拼接，包含稿件自带引言、附录与随文材料，图片另计。"
        "当前产品长度按 risks 收到的编号正文列表序列化，含块号和节标题，不含另传的引言、主张、提示和 schema。"
        "token 使用本地有指纹的 o200k_base。占位符命中表示成功遮盖过文字，仍需独立检查全文的匿名性。"
        "JSON 同时给出触发的论文数、块数和总出现次数。")
    add(table(["真实输入路线","尝试","解析成功","author 流程可送读","strict 流程可送读","author 缺测"],
        [[a,r["attempts"],r["parsed"],r["author_ready"],r["strict_ready"],count_rate(r["missing"])] for a,r in g["production_by_route"].items()]))
    native=g["native_tex_development"]
    add(f"上表是 screen 200 篇的实际产品入口重放，双载体同稿各走一次，至少一路可送读 {g['product_any_route_ready']}/200 篇。"
        f"再与历史主文核验相交有 {g['product_ready_and_archive_cleared']} 篇，用于文字预算。"
        f"另从 CCF 开发原始 TeX 工程重放 {native['n']} 篇，author 通过 {native['author_ready']} 篇。"
        "这组公开预印本只用于解析体检。研究归档的 .tex 常是章节转录，扩展名不足以证明它是可编译的工程。"
        "归档 TeX 失败主要来自缺可辨识引言标题，真实工程则遇到须编译的条件分支、包含文件类型和结构解析。"
        "PDF 依赖可复制文字、正确读序和可辨识节标题。表格列错位、图像遗漏、证明在外部附件等问题还需回原页。")
    add("历史核验允许核对原图并隔离科学内容无法恢复的稿件。按原载体隔离比例为 " +
        "，".join(k+" "+count_rate(v) for k,v in g["archive_gate_by_carrier"].items())+"。"
        "18 篇历史匿名抽查中暴露投稿作者或录用状态均为 0。这是抽查结果。产品 author 自动处理身份线索，strict 另检查首页和原文，二者的通过率不能代替对页图与正文的独立去敏复查。")
    add(table(["正文引用","原块未定位","唯一纠正后仍未定位","独立抽查支持 / 抽查数"],
        [[NAMES[a],count_rate(v["all_locations"]["unlocated_at_original_block"]),count_rate(v["all_locations"]["unlocated_after_correction"]),
          f"{v['verdicts'].get('supported',0)} / {v['audited_citations']}"] for a,v in h["citations"].items()]))
    add("引言主张未定位 "+count_rate(h["claims_unlocated"])+"。历史定位规则允许唯一匹配纠正块号，对图像另核标签。"
        "当前产品要求指定块内唯一的连续短引。截断、跨块、重复短句及引用中出现遮盖符会影响交付，可重选的引用另有一次重选请求。"
        "上表的支持数来自既有同模型独立抽查，定位成功本身只说明能找到出处。当前四份工程回执只有同一作者稿，无法据此推出当前产品逐条引文总体失败率。")
    add("**美元 / 篇。K=2、3 表示独立重跑整条读法。**")
    costs = g["budget_usd"]
    add(table(["方案","Batch K1 / K2 / K3","Sync K1 / K2 / K3","单轮 P90 Batch / Sync"],
        [[name,*[" / ".join(f"{r[t][str(k)]['mean']:.4f}" for k in (1,2,3)) for t in ("Batch","Sync")],
          " / ".join(f"{r[t]['1']['p90']:.4f}" for t in ("Batch","Sync"))]
         for key,name in (("historical_direct_receipt_mix","全文直读，116 篇历史用量，含图及实测缓存"),
                          ("historical_claims_plus_verify_receipt_mix","历史主张 + 四轴核证及综合分，含图"),
                          ("product_claims_risks_text_estimate","现产品 claims + risks，文字估算"),
                          ("product_output_cap_scenario","现产品，输出达到两段 token 上限情景"),
                          ("product_observed_one_manuscript_receipt_mix","同一作者稿四份产品回执，按实测用量重计"))
         for r in [costs[key]]]))
    add(f"价格沿用仓库 gpt-6.2-sol 每百万 tokens 费率。普通输入 / 缓存读取 / 缓存写入 / 输出分别为 "
        "Batch 1 / 0.05 / 1.25 / 5 美元，Sync 2 / 0.10 / 2.50 / 10 美元。单次输入超过 272,000 切至长上下文费率。"
        "历史直读的 Batch 是已计费回执复算，Sync 是相同用量换价。"
        f"现产品对每篇离线序列化两段真实提示及 schema，每段加 32 tokens 报文余量。待生成的主张加 {g['product_claims_payload_allowance_tokens']} tokens，取自历史可用主张包中位数。"
        f"两段输出分别按同稿实测均值 {g['product_measured_output_assumption']['claims']} 和 {g['product_measured_output_assumption']['risks']} tokens 估计。"
        "预计价采用普通输入，未计缓存写入附加费或重跑间缓存折扣。输出上限情景用 1,700 和 4,200 tokens，新稿长度仍会影响价格。"
        "以上均不含可选引文重选、另行 V1 引言打分、检索服务、OCR 或重试，不能作为 Stage 1 账单上限。"
        "[读者和价格](../../publication_review/reader.py) · [Batch 费率](../../publication_review/batch.py) · [编号与去敏](../../publication_review/source.py)")
    add("## 5　投稿前文献检索的可行性")
    same_edition = h["common_version_bound"]["editions"]["ICLR-2025"]
    add("斯坦福公开结果取自 ICLR 2025。300 篇抽样中去除 3 篇撤稿，用 150 篇拟合七个维度到 1–10 总分的线性映射，余下 147 篇测试。"
        "AI 对一位人评 ρ=0.42、人对人 0.41。预测录用的 AUC 分别为 AI 0.75、单个人评 0.84。"
        "公开工作流会找 arXiv 相关论文并选用摘要或全文总结，当前上传页注明分析前 15 页。其技术说明未提供可重放的投稿时点检索快照。"
        f"本地同届只有 {same_edition['n']} 篇共同有效，全文直读对一位人评的 ρ 为 {metric(same_edition['arms']['black']['rho_one_reviewer'])}。"
        "本地估计每篇等权，选稿、训练与检索条件均与斯坦福不同。 "
        +link("斯坦福技术说明",src["Stanford technical overview"])+" · "+link("公开入口",src["Stanford public intake"]))
    add("1. **建立时间边界。** 按上表冻结全文截止 UTC，按版本登记可证明的公开时刻及来源。仅保留公开时间上界严格早于截止且可取回当时字节的版本。"
        "只有日期且不知时区时取可能区间的最晚时刻，与边界重叠即隔离。只有年份时默认不入，除非有独立的截止前快照证明当时内容。"
        "arXiv 的 submittedDate 和 v1 的 published 均用来粗筛，提交与正式公告有时差，需要核对当时版本的摘要或 PDF。 "
        +link("arXiv API",src["arXiv API"])+" · "+link("arXiv 公告时点",src["arXiv announcement"]))
    add("2. **只做候选发现。** 用匿名正文的任务、方法、对比和评测关键词离线构造查询。优先用冻结的 arXiv 分区建立本地 BM25 索引。"
        "API 可用 ti/abs 加 submittedDate 粗筛。OpenAlex 的 to_publication_date 和 Semantic Scholar 的 publicationDateOrYear 可补充 DOI 或 arXiv ID。"
        "后两者的日期精度、主载体和版本可能不同，须回到原始公告、历史网页或论文快照确认。控制公开接口额度，命中缓存后离线重放。 "
        +link("OpenAlex 日期",src["OpenAlex dates"])+" · "+link("筛选",src["OpenAlex filters"])+" · "+link("免费额度",src["OpenAlex free allowance"])+" · "+link("Semantic Scholar 接口",src["Semantic Scholar Academic Graph"]))
    add("3. **在本地排除自身及引用它的论文。** 管理端持有待评稿各版本、曾用题名、摘要、DOI/arXiv/forum 别名。对候选按标识相交、规范化标题和摘要的近似重复分别拦截，任一命中则整族排除。"
        "还要检查候选当时版本的引用表，剔除引到目标任何早期预印本、改名版或会议版的文献。引用表缺失、别名未消歧和相似度灰区隔离。"
        "识别目标身份的资料仅供过滤，读者只收匿名编号和核准的截止前证据。")
    add("4. **阻断时间以外的泄漏。** 在合格候选上重排，不使用当今被引数、后引文章、推荐图、审稿网页、评论、录用状态或搜索摘要里的事后信息。"
        "后验搜索排名本身会偏向后来热门文献，历史结论应以截止前快照本地检索为准。保存查询词、别名版本、截止、候选及剔除理由、历史版本 ID 和内容哈希，按稿件族隔离样本。"
        "这能约束外部证据。覆盖不足的来源、欠缺版本的摘录、没有识别出的改名稿、数据库收录滞后和模型预训练记忆仍会留下盲区。")
    add("仓库中的离线小样验证了边界时刻、日期缺失、旧文新版本、改名自引和引用链不全时的拒收逻辑。"
        "样例对标题和摘要分别计算归一化字符串相似度，达到 0.90 剔除，0.75 至 0.90 之间隔离。阈值尚待真实语料标定。"
        "本轮真实论文检索次数为 0，检索召回率、误剔率和相对全文直读的增益均未实测。")
    add("## 离线复算")
    add("从仓库根目录运行。请保留研究归档和仓库已有的离线依赖。环境为 Python 3.12、NumPy、h5py、PyArrow、tiktoken（本地固定词表）及作者工具既有解析依赖。"
        "脚本只读取指定开发来源，使用本地依赖完成复算。输入指纹、统计分母、逐盲号清单与用量在机器结果内。")
    add("```sh\nbash evaluation/fulltext_ruler/run.sh test\nbash evaluation/fulltext_ruler/run.sh\n```")
    add("[机器结果](summary.json) · [复算入口](../../evaluation/fulltext_ruler/run.py) · [单元测试](../../evaluation/fulltext_ruler/test_stage0.py)")
    return "\n\n".join(blocks)+"\n"
