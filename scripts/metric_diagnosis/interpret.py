"""Write the report's interpretation from the frozen decision rules and the recorded counts."""
from layout import read, write, ROOT, fixed
from scripts.metric_diagnosis.score import METRICS

def main():
    validation=read(ROOT/'validation.json')
    system=read(ROOT/'systems.json')['summary']['pair']
    labels={'legacy':'有用门槛','decisive':'关键命中','pair':'同篇盲选'}
    stat=validation['metrics'];n=system['n'];v=system['counts']
    def count(m,t,kind):return stat[m][t]['counts'].get(kind,0)
    fact=count('pair','fact','correct');importance=count('pair','importance','correct')
    art=count('pair','noise','artificial');unresolved=count('pair','noise','undetermined')
    valid=[m for m in METRICS if validation['gate'][m]['eligible']]
    assert not valid and stat['pair']['importance']['certified']==4
    total='、'.join(f'{count(m,"weakened","correct")}/20' for m in METRICS)
    noise='、'.join(f'{count(m,"noise","artificial")}/20' for m in METRICS)
    lead=(f'在事实被改错的 10 对中，同篇盲选认出 {fact} 对。在原文可核对且独立评审认可轻重的 4 对中，认出 {importance} 对。'
          f'三种指标在有可靠方向的削弱对中均未确认判反，差别主要来自打平和待裁。40 篇旧答盲选得到直读 {v["B"]} 胜、加 IR {v["C"]} 胜、{v["tie"]} 平、{v["undetermined"]} 待定。'
          '目前缺少足够的独立编辑排序，无法凭这批票决定哪套系统整体更好。')
    titles=[f'三种评法分别认出 {total} 次实质削弱',f'等义对照分别产生 {noise} 次确定差异',
            f'同篇盲选中直读 {v["B"]} 胜、加 IR {v["C"]} 胜']
    h=read(ROOT/'prior_recount.json')['papers']
    def states(k):return {a:h[k][a]['decisive'] for a in 'BC'}
    assert states('A09-2025')=={'B':True,'C':False}
    natural=(f'按旧有用门槛，两组在全部 {n} 篇打平。旧关键命中给直读 1 胜，另有 9 篇至少一边待裁。'
        '唯一确定分出高低的 A09-2025 中，双方都提醒记录变化可能来自信任加深或处境改变。'
        '原裁判接受直读额外指出的“拿后来记录回改早期标签”风险，把加 IR 对记录时点的要求评为小修。'
        '编辑是否会因此改变对建模真值的判断，可以在下方逐字对照。'
        f'本轮两次换序都支持的票为直读胜 {v["B"]} 篇、加 IR 胜 {v["C"]} 篇，另有 {v["tie"]} 篇平局、{v["undetermined"]} 篇待定。')
    decision=(f'要挑给编辑看的意见，可以先核对核心事实和证据，再把同篇两条完整意见匿名交换顺序比较，并单记附带估算。'
       f'这项盲选对 10 个可回到原稿定案的事实差异识别出 {fact} 个，在 20 个同义或相同意见对中制造 {art} 次确定差异，另有 {unresolved} 对待定。'
       '旧有用门槛适合检查能否交付一条可用意见，保留原判词中的“正确但次要”和“事实错误”才能看见具体差别。关键命中可以标出应回读的论文，使用时须同时保留未中和待裁。'
       '重要性只有 4 对获得独立模型参照，低于冻结的 5 对最低要求。这轮不能用任何一个指标决定部署直读还是加 IR，也不能断言两套系统等效。')
    cases=[dict(id='O06-2025',title='同获“有用”，一条却能让算法在具体实例上作出相反判断',
          evidence='问题定义要求连通解的大小至多为预算。定理 1 的接受步骤只查看大小恰等于预算的表项。取一个三角形及一个孤立点，预算为 4，枚举全部顶点子集，可以找到大小为 1、2、3 的可行解，找不到大小为 4 的连通解。',
          interpretation='直读给出了有解却会被拒绝的实例。加 IR 提醒下界所用假设还要覆盖单侧错误的随机算法。两条意见都成立。前一条可用四个点复算，后一条的重要性取决于论文采用的猜想约定。独立深读据此优先直读。',
          quotes=[dict(page=4,quote='size at most b̄, such that S induces a connected subgraph of G.'),dict(page=11,quote='a weight w such that T[r, b̄, w][([0], c)] = 1, and rejects otherwise.')]),
       dict(id='B04-2025',title='看的是两句不同的话，两条意见都改变了对数据的解读',
          evidence='表 I 分别给出三个模型样本中的问题频率。问卷只有汇总的五级评分。图 3 则以各行类别的出现数作分母。有可读性问题时约 74% 也有逻辑问题，反过来仅约 5%。',
          interpretation='直读限定了样本频率能推广到哪些模型。加 IR 纠正了从一个类别寻找另一个类别时该用的条件概率。两者影响不同的结论，独立深读认为两条对编辑同样有用。',
          quotes=[dict(page=4,quote='how frequently they encountered the inefficiency reported'),dict(page=7,quote='normalized row-wise by the total occurrences of the corresponding category.')]),
       dict(id='B03-2024',title='分母错误可以确认，加 IR 附带的 92% 估算仍缺一项计数',
          evidence='第 6 页给出全部 5,769,412 条流，第 11 页说只能对约 320 万条流推断证书大小。另一分类器的 96.35% 来自筛选后的输入。只有在已列出的两项剔除涵盖全部排除条件时，折算到所有流的良性判定占比才约为 92%。正文未给出该分类器最后处理的总数。',
          interpretation='两条意见都抓住了误用全体分母这一点。旧有用门槛两条都通过，旧关键命中确认了直读，加 IR 的附带估算使该条待裁。独立深读认可双方对核心问题的判断。下方两张新盲票分别记录了核心事实与附带推断。',
          quotes=[dict(page=6,quote='5,769,412 relate to TLS 1.3'),dict(page=11,quote='obtain certificate sizes for 3.2M flows'),dict(page=11,quote='258K TLS 1.3 flows were also discarded')])]
    write(ROOT/'interpretation.json',dict(lead=lead,titles=titles,systems=natural,decision=decision,cases=cases))
if __name__=='__main__':main()
