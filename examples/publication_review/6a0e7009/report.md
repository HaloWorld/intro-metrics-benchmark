# 作者改稿报告

稿件 6a0e7009 · Schema v1.0.0 · 全文

**引言总分　10.5 / 16**

高于 95.7% 的顶会录用样本（243/254 篇，另有 5 篇同分）。

这是本稿引言分在录用样本中的位置，不是录用概率。

## 核心主张

> 即使未知分布由标准高斯经单隐藏层 ReLU 网络推送得到，且每个输出坐标只使用对数级数量的 ReLU、权重受多项式界约束，也存在多项式时间统计查询（SQ）算法无法学习的最坏情形。

## 优先改动 Top 3

正文发现 1 项高风险问题，请先核实

高风险 1 · 次要提醒 2 · 主文未展开 2

1. [用复制输出坐标扩大维数后，是否仍能得到引言所称的高斯不可区分性？](#risk-promise_match-1)　高风险 · 证据与承诺匹配度
2. [④ 问题分量 2/4](#intro-leverage)　比录用均值高 0.02
3. [② 作用机制 2.5/4](#intro-mechanism)　比录用均值高 0.63

<details><summary>引言四项得分与参考均值</summary>

| 参考组 | 篇数 | 前作推进 | 作用机制 | 证据匹配 | 问题分量 | 总分 |
|---|---|---|---|---|---|---|
| 本稿 | 1 | 3 | 2.5 | 3 | 2 | 10.5 |
| 顶会录用均值 | 254 | 2.20 | 1.87 | 1.81 | 1.98 | 7.86 |
| 顶会拒稿均值 | 78 | 1.88 | 1.62 | 1.42 | 1.86 | 6.78 |
| CCF-A | 27 | 2.15 | 2.09 | 2.06 | 1.94 | 8.24 |
| CCF-B | 29 | 2.19 | 1.90 | 1.55 | 2.07 | 7.71 |
| CCF-C | 29 | 2.02 | 1.93 | 1.31 | 1.93 | 7.19 |
| 目录外 | 28 | 1.62 | 1.50 | 1.14 | 1.89 | 6.16 |

</details>

## 引言四项改稿建议

<a id="intro-advance"></a>

### ① 相对最接近前作的推进　3 / 4

比录用均值高 0.80

**主要保留**　引言把已知的 SQ 困难实例推进到了更浅、更小的网络，但没有刻画困难性从何种深度和规模开始出现，也没有证明这一推进适用于 SQ 之外的算法。

**改写建议**　用相同的输入维数、网络深度和权重限制，把前作下界与本文下界并排说明。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 只有新颖性口号，或所称新增能力与引言自己的陈述矛盾。 |
| 1 分 | 知道作者改了什么，但最近的有关方法或同条件下的差异缺一环。 |
| 2 分 | 与相关前作在可比设定下说清楚具体变化。同范式的常规改进、组件替换、只提高局部指标或效率，一律止于 2 分。 |
| 3 分（本稿） | 引文同时交代可辨认的前作、它完成任务必须依赖的硬前提或根本代价（或它实质做不到的任务）、以及本文在可比设定下实际去掉该条件或代价、或完成了这件事的结果。新的内部步骤、同一任务跑得更好或更快，都不能单独满足这一级。 |
| 4 分 | 交代此前一类方案的共同边界、适用条件以及新旧在可比条件下的结果；跨过该边界后，有原来不可行的一类能力、被推翻的一般结论或量级上的可行性变化。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0081**　When $x$ is Gaussian, the aforementioned work of \[CGKM22\] derives hardness for learning two-hidden-layer networks with polynomial size for all SQ algorithms, as well as under cryptographic assumptions \(see also \[DV21\]\).

> **I0082**　It is not hard to show \(see supplement\) that this lower bound immediately implies a lower bound for the unsupervised problem.

> **I0026**　We show there is no polynomial-time statistical query \(SQ\) algorithm which can learn the distribution of $f\\left\( g\\right\)$ , when $g \\sim \\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ and each output coordinate of $f$ is a one-hidden-layer neural networks of logarithmic hidden size.

> **I0034**　- Any ${SQ}$ algorithm which can distinguish between ${D}\_{f}$ and $\\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ with high probability for all $f \\in \\mathcal{F}$ requires ${d}^{\\omega \\left\( 1\\right\) }$ time and/or samples.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-mechanism"></a>

### ② 机制为何解决限制　2.5 / 4

比录用均值高 0.63

**主要保留**　引言说明了如何在压低权重的同时保持低阶矩，但所选证据没有接全从一维矩匹配到保持小规模的高维困难实例这一环。

**改写建议**　在保持低阶矩的构造后补一句，交代怎样嵌入高维网络而仍满足规模限制。

②项可用评测设计怎样区分备选解释、定理依靠什么条件或观测怎样排除混杂来说明。请勿为了提高这一项而虚构新机制。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 只有模块名、目标或口号，或所述作用方向与主张相冲突。 |
| 1 分 | 改动和预期效果都提到了，连接两者的关键环节仍空着。 |
| 2 分 | 旧限制、改变的环节和预期作用能连成一条链；常规机制把设计解释通顺即可。 |
| 2.5 分（本稿） | 已满足 2 分条件，且原句有进一步的证据；距 3 分还差一个能具体指出的环节。 |
| 3 分 | 说全旧限制如何产生、所改环节、作用结果。还须解释为何这条链绕开一项具体的核心权衡，或给出能把所称机制与一个具体替代解释区分开的关键对照。 |
| 4 分 | 具备 3 分的机制链，进一步点明偏离常规预期的关键原因；再用能区分两种解释的结果、必要性论证或反例说明为什么偏偏这个环节决定结果。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0049**　\[DKS17\] showed that if $D$ ’s moments match those of $\\mathcal{N}\\left\( {0,1}\\right\)$ up to some degree $m$ , then under mild conditions, any SQ algorithm for this task requires at least ${d}^{\\Omega \\left\( m\\right\) }$ queries \(Lemma 3.3\).

> **I0061**　It is not hard to ensure the existence of such $f$ with essentially infinite weights \(Corollary 4.2 and Lemma 4.4\).

> **I0063**　We design and analyze a certain ODE which defines a one-parameter family of perturbations to $f$ , such that the low-degree moments of the corresponding pushforwards remain unchanged over time.

> **I0064**　By evolving along this family over an inverse-polynomial time scale, we obtain a network with polynomially bounded weights whose pushforward matches the low-degree moments of $\\mathcal{N}\\left\( {0,1}\\right\)$ .

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-support"></a>

### ③ 核心主张与证据的匹配　3 / 4

比录用均值高 1.19

**主要保留**　结果支持的是 SQ 模型中存在困难族的最坏情形结论，不支持一般计算不可解，也没有给出与下界匹配的上界。

**改写建议**　分别写出学习下界与高斯检验结论所需的输出维数和误差条件，给出对应定理编号。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 没有可核查的发现，或所举结果直接抵触核心主张。 |
| 1 分 | 有观察、数字或定理名，但对象、比较或条件缺到无法判断是否支撑核心主张。 |
| 2 分 | 引言里的结果或命题能支撑限定场景中的常规结论；主要比较清楚，重要对照或外推范围仍有限。 |
| 3 分（本稿） | 主张的范围、匹配的比较或命题和结果均明确。引文还须给出应对一个主要混淆的有区分力对照、明确的适用边界或一项能检验核心结论的反例。 |
| 4 分 | 实际主张范围和限制明示，且能排除最有力的替代解释。可以是具区分力的关键对照加一个实质不同设置的独立印证，也可以是显式假设下的结论加紧界、必要条件或反例。结论的边界须与这些证据一致。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0026**　We show there is no polynomial-time statistical query \(SQ\) algorithm which can learn the distribution of $f\\left\( g\\right\)$ , when $g \\sim \\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ and each output coordinate of $f$ is a one-hidden-layer neural networks of logarithmic hidden size.

> **I0032**　- For all $f \\in \\mathcal{F},{\\mathrm{d}}\_{\\mathrm{{TV}}}\\left\( {\\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\) ,{D}\_{f}}\\right\) = \\Omega \\left\( 1\\right\) ,{}^{1}$

> **I0033**　- Every output coordinate of $f$ is a sum of $O\\left\( {\\log d/\\log \\log d}\\right\)$ ReLUs, with poly\(d\)-bounded weights.

> **I0034**　- Any ${SQ}$ algorithm which can distinguish between ${D}\_{f}$ and $\\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ with high probability for all $f \\in \\mathcal{F}$ requires ${d}^{\\omega \\left\( 1\\right\) }$ time and/or samples.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-leverage"></a>

### ④ 问题分量与推进杠杆　2 / 4

**最弱项** · 比录用均值高 0.02

**主要保留**　下界说明允许输出任意近似分布也不能绕开这一 SQ 障碍，但引言没有展示它如何在不同任务中产生可核查的下游结果。

**改写建议**　说明下界排除了哪一类统计查询学习器，并写出这些学习器可用的精度与查询预算。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 只有重要性、首创或榜单口号，看不到谁受到什么限制。 |
| 1 分 | 说出具体不便，谁被卡住、后果或改善怎样传到使用者，至少一环仍只靠猜。 |
| 2 分（本稿） | 具体痛点、受影响对象和直接改善连得起来；收益局限于当前任务、实现或一组相近条件。 |
| 3 分 | 选句合起来须交代哪类不同问题或使用者反复受到同一个具体瓶颈限制，以及推进后哪个可核查的下游结果已得到，或哪条明确的一般条件保证可以做到什么。列用途、预计会受益、同一任务上提分均不够。 |
| 4 分 | 具备 3 分的两环。还要在引文中同时给出旧约束曾使哪类有意义的下游工作不可行，如今为何或在什么条件下可行，以及实质不同场景的兑现或一条边界明确、能迁移到一类问题的保证。领域很大、提高幅度很大都不能单独成立。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0009**　The learner is given $n$ samples from $D$ , and their goal is to output the description of some distribution which is close to $D$ .

> **I0026**　We show there is no polynomial-time statistical query \(SQ\) algorithm which can learn the distribution of $f\\left\( g\\right\)$ , when $g \\sim \\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ and each output coordinate of $f$ is a one-hidden-layer neural networks of logarithmic hidden size.

> **I0036**　Note this implies hardness even of improperly learning such pushforwards: not only is it hard to recover the parameters of the network or output a network close to the underlying distribution ${D}\_{f}$ , but it is hard to learn any distribution close

> **I0037**　to ${D}\_{f}$ .

I=引言段 · B=正文段 · A=归档引言段

</details>

## 正文风险自查清单

<details><summary>本次正文核查对照的 3 条引言承诺</summary>

<a id="target-1"></a>

① There is a family of small, one-hidden-layer ReLU Gaussian pushforwards that are a constant total variation distance from a standard Gaussian, yet no efficient statistical query \(SQ\) algorithm can distinguish all members from that Gaussian.

> **A009**　yet no efficient SQ algorithm can distinguish them from a Gaussian

I=引言段 · B=正文段 · A=归档引言段

<a id="target-2"></a>

② The distinguishing lower bound also rules out efficient improper learning in the SQ model: allowing the learner to output a distribution outside the network class does not avoid the lower bound.

> **A010**　this implies hardness even of improperly learning such pushforwards

I=引言段 · B=正文段 · A=归档引言段

<a id="target-3"></a>

③ A finite-time ODE perturbation yields a ReLU network with polynomially bounded weights while preserving the low-degree moments of its Gaussian pushforward.

> **A016**　the low-degree moments of the corresponding pushforwards remain unchanged over time

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="risk-promise_match-1"></a>

### 用复制输出坐标扩大维数后，是否仍能得到引言所称的高斯不可区分性？

高风险（可能动摇核心主张，须重点核实） · 证据与承诺匹配度

若这种扩维改变了检验问题，较高维的承诺需要另外论证。

**核查动作**　把学习下界与对高维高斯的检验结论分开陈述，检验复制坐标后的联合分布是否仍满足后者假设。

> **B0056**　by a padding argument \(i.e. by duplicating output coordinates\)

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-robustness-1"></a>

### 平滑后仍能分离的结论在哪些噪声尺度和矩阶上成立？

次要提醒（行文澄清或笔误修补即可） · 跨设置与消融

**核查动作**　把噪声尺度随矩阶变化的条件写进界中，并列出固定尺度下能得到的结论。

> **B0132**　we convolve a suitable scaling of the pushforward by a thin Gaussian

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-rigor-1"></a>

### 式（2）改写时，对角因子的次序可能写反

次要提醒（行文澄清或笔误修补即可） · 推导与设计严谨性

现有文字只够定位这个疑点。

**核查动作**　从同一行约束重新代入简化后的速度式，并核对初值。若是排印次序问题，给出更正及其不影响后续界的理由。

> **B0107**　Then \(2\) is equivalent to

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-rigor-2"></a>

### 可逆性和连续性的辅助推导指向补充证明，主文未展开该步

主文未展开该补充细节 · 推导与设计严谨性

**核查动作**　给出附件的引理号，并在主文写明调用它所需的条件。

> **B0116**　Fact 2.1, see supplement

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-comparators_cost-1"></a>

### 与先前两隐层结果比较时，从监督到无监督下界的传递步骤指向补充材料

主文未展开该补充细节 · 基线公平性与隐性代价

**核查动作**　标明该归约的位置，并并列列出两种设定的网络大小与查询精度。

> **B0030**　\(see supplement\) that this lower bound immediately implies a lower bound for the unsupervised problem

I=引言段 · B=正文段 · A=归档引言段

<details><summary>技术审计与回执</summary>

稿件 6a0e7009973d6159266fffd6

| 范围 | 匿名检查 | 完整度检查 |
|---|---|---|
| 引言 | 已核对归档门禁与来源 | 已核对归档门禁与来源 |
| 正文 | 已核对归档门禁与来源 | 已核对归档门禁与来源 |

引言　已绑定归档匿名稿与材料门禁。

引言　分项及保留意见取自原答；样板的中文改写建议和核查问句由编辑整理。

正文　同版全文及其配图已通过历史材料门禁。

正文　本次按原正文块号复核。

正文　逐字定位与判断是否正确分别核算。

唯一回指　24 次文字引用通过，0 次图像引用按图块及文件指纹通过，0 次未通过。多项共用一处时分别计次。

各行列出原回执的用量和费用。合计只计入本次新增。

| 阶段 | 来源 | 模型 | 输入 tokens | 输出 tokens | 费用 |
|---|---|---|---|---|---|
| 编号 V1 | 历史回执 · Batch | gpt-6.2-sol / medium | 7624（缓存读 3729、写 3892） | 1271 | <span title="$0.01140945">$0.01</span> |
| V3 引言立靶 | 历史回执 · Batch | gpt-6.2-sol / medium | 3978（缓存读 0、写 3975） | 491 | <span title="$0.00742675">&lt;$0.01</span> |
| V3 正文四项 | 历史回执 · Batch | gpt-6.2-sol / medium | 24317（缓存读 1658、写 22656） | 2103 | <span title="$0.0389209">$0.04</span> |
| 合计（本次新增） | — | — | 0（缓存读 0、写 0） | 0 | <span title="$0">&lt;$0.01</span> |

</details>

<details><summary>公开评分标准与实证依据</summary>

### 引言总分怎么算？

评分只读匿名引言，先确定主要结果要支持的那一条核心主张，再用四项量表评同一条主张。「前作推进」看比前作多做到了什么，「作用机制」看为什么能做到，「证据匹配」看原句能支撑多大范围的结论，「问题分量」看这项进展帮谁解决了什么困难。

每项只凭引言原句给 0–4 分，以 0.5 分为一档。四项等权相加，满分 16。

单项 2 分代表规范合格的常规推进，3 分需要有原句能说明的实质亮点，4 分留给突破已有边界的罕见进展。四项各得 2 分就是 8/16。作为参照，这批顶会录用稿的平均引言分为 7.86/16。

展开每项引言建议下的「本项 0–4 分判定标准」，可以对照各档要求和本稿所在档位。半分表示原句已能支持比低一档更多的内容，距高一档还差一个能具体指出的环节。

### 为什么正文风险不扣总分？

历史测试中，把正文核查结果折成一个总分，区分录用稿与拒稿的表现反而更弱。一个可修的笔误也不该拉低整稿分数，因此正文疑点单列成清单，供你逐项核查。

从同一届顶会取一篇录用稿和一篇拒稿配成一对，看哪种方法更常把录用稿排在前面。同分算对一半，随机猜测平均能排对 50%。

**四种评分方法把录用稿排在前面的比例**

| 评分方法 | 排对比例 |
|---|---|
| 按四项量表评引言 | 72.3% |
| 直接读全文打分 | 71.2% |
| 直接读引言打分 | 66.9% |
| 四项正文风险加总 | 65.4% |
| 随机猜测 | 50% |

这次比较只纳入四种方法都得到有效评分的 111 篇历史匿名稿。录用稿与拒稿在同一届会议内配成 420 对，同分的一对按半对计。四项正文风险加总的旧方法排对 65.4%，现已弃用。另一种正文综合评分排对 67.1%，也低于引言四项。

### 为什么每条结论都附原文？

报告要求先逐字摘出原句，再凭原句给引言打分或指出正文风险。相比直接通读引言给一个综合分，这样更容易查到判断落在哪句话上。另一个模型独立抽查了这些引文，逐条回答「所附原句能否支撑这条判断？」

**抽查中，所引原句能支撑判断的比例**

| 判断来源 | 获原句支持的比例 |
|---|---|
| 引言单项评分 | 90.6% |
| 正文风险判断 | 89.0% |
| 直接读引言给总分 | 12.5% |

按「原句能支撑判断的条数 / 抽查条数」计，引言单项评分为 174/192，正文风险判断为 170/191，直接读引言给总分为 6/48。三组抽查的对象和样本量不同。

在引言单项评分和正文核查的抽查中，仍有约一成判断的推理可能偏牵强。报告保留全部所引原句，请对照原文核实判断是否成立。

### 参考样本和“高于 XX%”怎么来的？

各组引言都由 gpt-6.2-sol 按同一量表评分。只有四项评分齐全的稿件才计入有效篇数和均值。总分采用 16 分制。

| 参考组 | 有效篇数 | 总分均值 | 样本来源 |
|---|---|---|---|
| 顶会录用稿 | 254 | 7.86 | ICLR、NeurIPS 往届匿名初稿，来自初次评分和另行核对的两批稿件。 |
| 顶会拒稿 | 78 | 6.78 | ICLR、NeurIPS 往届匿名初稿，来自初次评分和另行核对的两批稿件。 |
| CCF-A | 27 | 8.24 | 2023–2025 年已发表论文的引言。 |
| CCF-B | 29 | 7.71 | 2023–2025 年已发表论文的引言。 |
| CCF-C | 29 | 7.19 | 2023–2025 年已发表论文的引言。 |
| 目录外 | 28 | 6.16 | 2023–2025 年已发表论文的引言。 |

- **首屏位次与前 10% 的门槛**　首屏只数引言分严格低于本稿的录用稿，同分另列。总分每 0.5 分一档，常有多篇同分。这批录用稿的第 90 百分位是 9.5/16。拿到这个分数就达到前 10% 的分数门槛。254 篇中有 211 篇严格低于它，另有 19 篇同分，所以恰得 9.5 分的稿件首屏显示“高于 83.1%”。同分稿可能跨在分界线两侧。
- **为什么 CCF 各档的有效篇数较少**　已发表论文按发表场所分为 CCF-A、B、C 和目录外四档。每档送评 30 篇。模型认出了稿件、文本异常或引文核验未通过的稿件不计入均值。各档样本较少，也跨越不同学科，均值会随抽到的论文而变，只宜作大致参照。

### 适用边界与注意事项

- **录用概率与录用稿内的排序**　前面的录用稿与拒稿配对中，引言四项排对 72.3%。另一项测试比较了 ICLR 2026 的 252 篇匿名稿，各种读法都对这批稿件给出了有效结果。gpt-6.2-astra 用同一量表评分时，把口头报告（Oral）排在海报（Poster）前面的配对占 60.8%。区分录用稿内部档次更难。两次测试的模型和比较对象不同，群体统计也无法换算成单篇稿件的录用概率。
- **评测、资源或理论稿**　这几类稿件在「② 作用机制」上容易被低估。请结合评测怎样区分备选解释、定理依赖哪些条件，或观察怎样排除混杂来理解分数。
- **正文的“高风险”提醒**　可修的符号笔误或表述问题有时会被放大。请回到所引原文，按列出的核查动作判断它是否影响核心主张。

</details>
