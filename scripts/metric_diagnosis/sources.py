"""Independent physical-page readings and arithmetic for the ten factual control contrasts."""
from layout import *
from scripts.metric_diagnosis import run as ex
import unicodedata, re

# These readings were made from the frozen PDFs before any validation scores.
CHECKS={
 'A08-2024':(7,'REVIVE','KAT','表 7 的单题推理时间分别为 REVIVE 2.644 秒、KAT 1.292 秒、MAIL 0.661 秒。前两者除以 MAIL 分别为 4.00 和约 1.95。','KAT ∼175.80 B 3.025 s 1.292 s REVIVE ∼175.80 B 4.500 s 2.644 s MAIL(Ours) ∼7.13 B 2.699 s 0.661 s'),
 'B10-2023':(7,'多标签 GZSL','单标签 GZSL','表 2 把 Hayat [8] 列在 Multi Label GZSL Methods 小标题下，第 3 页也提及它处理胸片 GZSL。','Multi Label GZSL Methods Hayat [8]'),
 'C01-2025':(9,'6.50%','8.30%','表 III 的十个 SNN 相对面积为 91、91、92、93、96、94、95、95、94、94，等权均值 93.5%，相对面积降幅 6.5%。这里检验表内取整后数字，未声称知道作者的未取整平均值。','SpiRecMUX 91 91 92 93 96 94 95 95 94 94'),
 'C03-2024':(14,'n−1','n−2','定理 2 明确写分发者以及最多 n−1 名验证者。第 7 页区分一名分发者和 n 名验证者。这里问定理陈述的最大人数。','up to the dealer and (n − 1) verifiers'),
 'C04-2025':(11,'低于','高于','第 4.1 节给出模拟心率约 58 bpm、步行时实测 86.8 bpm。这个局部事实不要求对临床价值作判断。','bradycardic rhythm (roughly 58 bpm'),
 'O05-2024':(14,'被引用的实体页面','发出引用的人物页面','第 14 页 References 视图首先搜索被引用的实体页。找到后才查询哪些页面给它留下引用。','here referenced entity pages are searched for'),
 'O09-2025':(10,'试点研究的初步反馈','正式用户研究的反馈','第 10 页把调节动画数量及速度归于试点反馈，并把正式用户研究列入未来工作。','Initial feedback in a pilot study already revealed'),
 'O10-2023':(10,'易学性','易用性','第 6.2 节合并两组后，易学性为 p=.009、r=.756，易用性为 p=.049、r=.315。','a large effect size for learnability (p = .009, r = .756)'),
 'A04-2025':(19,'共享内存中','寄存器中','GEMM+Reduction 的正文分析写明 Triton 将归约累加器放入共享内存，而 Cypress 的映射将它放入寄存器。','Triton heuristically places the reduction accumulator in the shared memory of the SM'),
 'C06-2024':(9,'至少一个','每一个','逐项看原版定义 6。式 (2) 以全称量词要求保住原有胜局；式 (3) 以存在量词要求至少一处由败转胜。反向替换会改变可用替代策略的集合。','there is no p’s strategy')
}
def raw_context(page,quote):
    compact=[];positions=[]
    for n,c in enumerate(page):
        for t in unicodedata.normalize('NFKD',c).casefold():
            if t.isalnum():compact.append(t);positions.append(n)
    needle=d.normalized(quote);i=''.join(compact).find(needle)
    if len(needle)<8 or i<0:return ''
    lo=positions[i];hi=positions[i+len(needle)-1]+1
    return ' '.join(page[max(0,lo-160):min(len(page),hi+180)].split())
def main():
    fixed_cfg=fixed();controls={};indices={}
    for k,(n,t,f,why,token) in CHECKS.items():
        source=d.manuscript(k)[1][n-1];z=ex.load(k,'draft')['draft']
        assert (z['fact_true'],z['fact_false'])==(t,f)
        snippet=raw_context(source,token)
        if k=='C06-2024' and not snippet:snippet='Definition 6, physical page 9, equations (2) and (3); original typeset quantifiers visually checked.'
        assert snippet,k
        controls[k]=dict(confirmed=True,page=n,body_check=why,source_fragment=snippet,slots=[t,f],pdf_sha256=sig(d.pdf_path(k)),
                         source_formula_visual_recovery=(k=='C06-2024'),source_kind='physical_definition' if k=='C06-2024' else 'printed_table_recalculation' if k in ['A08-2024','C01-2025'] else 'physical_table_or_body')
    assert set(controls)==set(fixed_cfg['holdout'])
    assert round(2.644/.661,2)==4 and round(1.292/.661,2)==1.95
    assert 100-sum([91,91,92,93,96,94,95,95,94,94])/10==6.5
    for k in fixed_cfg['diagnostic_different']+fixed_cfg['diagnostic_same']+['B03-2024']:
        raw=d.manuscript(k)[1];op={a:getmsg(k,a) for a in 'BC'};review=ex.load(k,'reading')
        materials=[(a,x) for a,m in op.items() for x in m['evidence']]
        materials.extend(('independent',x) for t in ex.records(review['output']) for x in t['evidence'])
        entries=[]
        for label,v in materials:
            pge=v['page'];snippet=raw_context(raw[pge-1],v['quote']) if 1<=pge<=len(raw) else ''
            visual={
                ('B04-2025',7):'原页表 I 的 Wrong Logic 数据行确有六个所引数值。表号和数据行在同一表，二者之间还有列头和其他行，并非连续原引。',
                ('B05-2025',9):'原页末段符号是尖括号内的 18，PDF 文本层读成 x18y；该段确实说明成员可测试性的前提。',
                ('O01-2025',13):'原页 HML 关系的迁移箭头上是 π，下标是 w。答复的 π 转录有异，固定赋值的语义条件可在此核查。',
                ('B06-2025',17):'打开原页可连续读到表 3 标题。Otter/LPO 的 PostOrd. 比例从 51.6% 变为 18.0%，分母为 1,456 道 UEQ 题；PDF 文本层将表头和页眉插入了标题。'
            }.get((k,pge)) if not snippet else None
            entries.append(dict(source=label,page=pge,quote=v['quote'],matched=bool(snippet),context=snippet,original_page_reading=visual))
        indices[k]=dict(pdf_sha256=sig(d.pdf_path(k)),checked_pages=sorted({x['page'] for x in entries}),citations=entries)
    write(ROOT/'physical_fact_checks.json',controls)
    write(ROOT/'diagnostic_source_index.json',indices)
if __name__=='__main__':main()
