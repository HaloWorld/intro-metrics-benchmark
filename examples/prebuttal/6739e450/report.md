# 作者改稿报告

稿件 6739e450 · Schema v1.0.0 · 全文

**引言总分　8.5 / 16**

高于 60.6% 的顶会录用样本（154/254 篇，另有 32 篇同分）。

这是本稿引言分在录用样本中的位置，不是录用概率。

## 核心主张

> 在基于高斯过程的局部贝叶斯优化中，直接寻找后验下最可能下降的方向，而不是先降低梯度不确定性再沿期望梯度所指示的方向更新，能在引言所测的合成与真实函数上改善优化表现。

## 优先改动 Top 3

正文未发现高风险问题（另有 3 项次要提醒）

次要提醒 3 · 主文未展开 1 · 未见缺口 1

1. [① 前作推进 2/4](#intro-advance)　比录用均值低 0.20
2. [消融的三个任务都选自完整方法胜过 GIBO 的情形](#risk-robustness-1)　次要提醒 · 跨设置与消融
3. [④ 问题分量 2/4](#intro-leverage)　比录用均值高 0.02

<details><summary>引言四项得分与参考均值</summary>

| 参考组 | 篇数 | 前作推进 | 作用机制 | 证据匹配 | 问题分量 | 总分 |
|---|---|---|---|---|---|---|
| 本稿 | 1 | 2 | 2.5 | 2 | 2 | 8.5 |
| 顶会录用均值 | 254 | 2.20 | 1.87 | 1.81 | 1.98 | 7.86 |
| 顶会拒稿均值 | 78 | 1.88 | 1.62 | 1.42 | 1.86 | 6.78 |
| CCF-A | 27 | 2.15 | 2.09 | 2.06 | 1.94 | 8.24 |
| CCF-B | 29 | 2.19 | 1.90 | 1.55 | 2.07 | 7.71 |
| CCF-C | 29 | 2.02 | 1.93 | 1.31 | 1.93 | 7.19 |
| 目录外 | 28 | 1.62 | 1.50 | 1.14 | 1.89 | 6.16 |

</details>

## 引言四项改稿建议

<a id="intro-advance"></a>

### ① 相对最接近前作的推进　2 / 4

**最弱项** · 比录用均值低 0.20

**主要保留**　闭式解使算法能直接求取后验下降概率最大的方向，但引言未表明它在可比条件下去掉了前作完成局部优化所必需的输入或根本代价。

**改写建议**　用同一组观测说明前作怎样选方向、本文改用什么准则，以及这会在哪种后验下改变移动方向。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 只有新颖性口号，或所称新增能力与引言自己的陈述矛盾。 |
| 1 分 | 知道作者改了什么，但最近的有关方法或同条件下的差异缺一环。 |
| 2 分（本稿） | 与相关前作在可比设定下说清楚具体变化。同范式的常规改进、组件替换、只提高局部指标或效率，一律止于 2 分。 |
| 3 分 | 引文同时交代可辨认的前作、它完成任务必须依赖的硬前提或根本代价（或它实质做不到的任务）、以及本文在可比设定下实际去掉该条件或代价、或完成了这件事的结果。新的内部步骤、同一任务跑得更好或更快，都不能单独满足这一级。 |
| 4 分 | 交代此前一类方案的共同边界、适用条件以及新旧在可比条件下的结果；跨过该边界后，有原来不可行的一类能力、被推翻的一般结论或量级上的可行性变化。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0007**　\[13\], where a Gaussian process \(GP\) is used to model the objective function, and observations are designed to alternate between minimizing the uncertainty in the gradient of the objective at a given location, then moving in the direction of the expected gradient.

> **I0010**　Further and perhaps surprisingly, the expected gradient is not necessarily the direction maximizing the probability of descent - in fact, these directions can be nearly orthogonal.

> **I0014**　To this end, we derive a closed-form solution for the direction of most likely descent at a given location in the input space under a GP belief about the objective function.

> **I0017**　We demonstrate empirically that, across many synthetic and real-world functions, our method outperforms the aforementioned prior realization of this framework and is competitive against other, significantly more complicated baselines.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-mechanism"></a>

### ② 机制为何解决限制　2.5 / 4

比录用均值高 0.63

**主要保留**　引言说明相同的梯度不确定性不意味着相同的下降概率，但没有用对照检验直接针对下降概率是否正是优化表现改善的原因。

**改写建议**　把选择下降方向和挑选下一观测点分开写，各说明它改变哪个量。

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

> **I0007**　\[13\], where a Gaussian process \(GP\) is used to model the objective function, and observations are designed to alternate between minimizing the uncertainty in the gradient of the objective at a given location, then moving in the direction of the expected gradient.

> **I0009**　Specifically, it turns out that beliefs about the gradient with identical uncertainty may nonetheless have different probabilities of descent along the expected gradient.

> **I0010**　Further and perhaps surprisingly, the expected gradient is not necessarily the direction maximizing the probability of descent - in fact, these directions can be nearly orthogonal.

> **I0012**　With this insight, we propose a scheme for local Bayesian optimization that alternates between identifying the direction of most likely descent, then moving in that direction.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-support"></a>

### ③ 核心主张与证据的匹配　2 / 4

比录用均值高 0.19

**主要保留**　引言报告了合成与真实函数上的比较结果，但没有交代函数范围、评估预算或噪声条件，也没有说明一步下降概率的上界何时足以代表实际局部优化表现。

**改写建议**　把“表现更好”落实到具体任务与查询预算，并点明至少一个曲线落后的情形。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 没有可核查的发现，或所举结果直接抵触核心主张。 |
| 1 分 | 有观察、数字或定理名，但对象、比较或条件缺到无法判断是否支撑核心主张。 |
| 2 分（本稿） | 引言里的结果或命题能支撑限定场景中的常规结论；主要比较清楚，重要对照或外推范围仍有限。 |
| 3 分 | 主张的范围、匹配的比较或命题和结果均明确。引文还须给出应对一个主要混淆的有区分力对照、明确的适用边界或一项能检验核心结论的反例。 |
| 4 分 | 实际主张范围和限制明示，且能排除最有力的替代解释。可以是具区分力的关键对照加一个实质不同设置的独立印证，也可以是显式假设下的结论加紧界、必要条件或反例。结论的边界须与这些证据一致。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0007**　\[13\], where a Gaussian process \(GP\) is used to model the objective function, and observations are designed to alternate between minimizing the uncertainty in the gradient of the objective at a given location, then moving in the direction of the expected gradient.

> **I0014**　To this end, we derive a closed-form solution for the direction of most likely descent at a given location in the input space under a GP belief about the objective function.

> **I0015**　We then design a corresponding closed-form acquisition function that optimizes \(an upper bound of\) the one-step maximum descent probability.

> **I0017**　We demonstrate empirically that, across many synthetic and real-world functions, our method outperforms the aforementioned prior realization of this framework and is competitive against other, significantly more complicated baselines.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-leverage"></a>

### ④ 问题分量与推进杠杆　2 / 4

比录用均值高 0.02

**主要保留**　引言列举了多类昂贵黑箱优化任务，但只报告函数上的相对优化表现，没有展示此前不可行的下游工作如今在何种条件下可行。

**改写建议**　说明哪些昂贵的目标函数受查询次数限制，以及在这些任务上节省了何种评估。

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

> **I0001**　The optimization of expensive-to-evaluate, high-dimensional black-box functions is ubiquitous in machine learning, science, engineering, and beyond; examples range from hyperparameter tuning \[16\] and policy search in reinforcement learning \[2, 6\], to configuring physics simulations \[10\].

> **I0002**　High-dimensional global optimization faces an inherent difficulty stemming from the curse of dimensionality, as a thorough exploration of the search space becomes exponentially more expensive.

> **I0003**　It is more feasible to seek to locally optimize these high-dimensional objective functions, as we can then sidestep this inherent burden.

> **I0017**　We demonstrate empirically that, across many synthetic and real-world functions, our method outperforms the aforementioned prior realization of this framework and is competitive against other, significantly more complicated baselines.

I=引言段 · B=正文段 · A=归档引言段

</details>

## 正文风险自查清单

<details><summary>本次正文核查对照的 3 条引言承诺</summary>

<a id="target-1"></a>

① The posterior expected gradient need not align with the direction that maximizes the probability of descent; the two directions can be nearly orthogonal.

> **A004**　the expected gradient is not necessarily the direction maximizing the probability of descent

I=引言段 · B=正文段 · A=归档引言段

<a id="target-2"></a>

② The proposed optimizer has a closed-form direction of most likely descent and a closed-form acquisition function that optimizes an upper bound on the one-step maximum descent probability.

> **A005**　a corresponding closed-form acquisition function that optimizes \(an upper bound of\) the one-step maximum descent probability

I=引言段 · B=正文段 · A=归档引言段

<a id="target-3"></a>

③ The method outperforms the prior local Bayesian optimizer and is competitive with more complicated baselines.

> **A005**　our method outperforms the aforementioned prior realization of this framework

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="risk-robustness-1"></a>

### 消融的三个任务都选自完整方法胜过 GIBO 的情形

次要提醒（行文澄清或笔误修补即可） · 跨设置与消融

落后时两个组件各起什么作用？

**核查动作**　交代选任务的规则；可在一个落后任务重复消融，或明确消融结论仅覆盖优势任务。

> **B0117**　on three tasks that MPD outperforms GIBO

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-rigor-1"></a>

### 最可能下降方向的唯一性是否要求梯度均值非零？

次要提醒（行文澄清或笔误修补即可） · 推导与设计严谨性

**核查动作**　在命题旁写明均值和协方差条件，再单列零均值时方向并列的边界情形。

> **B0045**　the unique \(up to scaling\) most likely descent direction

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-promise_match-1"></a>

### 33D Hopper 图中后段蓝线低于多条基线

次要提醒（行文澄清或笔误修补即可） · 证据与承诺匹配度

引言的比较是否限定了任务和预算？

**核查动作**　分别报告早期查询收益与最终回报，并以 Hopper 标出优势的适用边界。

> **B0105 · 原图 579926d31fa8**　33D Hopper

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-comparators_cost-2"></a>

### 主文把复现实验的代码、数据和说明指向补充材料

主文未展开该补充细节 · 基线公平性与隐性代价

仅从本文还无法复核全部调参流程。

**核查动作**　标出补充材料内的文件名及参数表，分别列出各方法调参预算与单次查询开销。

> **B0154**　instructions needed to reproduce the main experimental results \(either in the supplemental material or as a URL\)?

I=引言段 · B=正文段 · A=归档引言段

<details><summary>已核查、未见缺口（1）</summary>

<a id="risk-comparators_cost-1"></a>

<details><summary>每种算法是否从同一组起点重复运行？</summary>

未发现明显缺口 · 基线公平性与隐性代价

正文明确说明各算法共享起点，重复十次。

**核查动作**　保留这条设置；在主要比较表的说明中指回该段。

> **B0098**　we run each algorithm ten times from the same set of starting points

I=引言段 · B=正文段 · A=归档引言段

</details>

</details>

<details><summary>技术审计与回执</summary>

稿件 6739e450e2e711dd08d124c8

| 范围 | 匿名检查 | 完整度检查 |
|---|---|---|
| 引言 | 已核对归档门禁与来源 | 已核对归档门禁与来源 |
| 正文 | 已核对归档门禁与来源 | 已核对归档门禁与来源 |

引言　已绑定归档匿名稿与材料门禁。

引言　分项及保留意见取自原答；样板的中文改写建议和核查问句由编辑整理。

正文　同版全文及其配图已通过历史材料门禁。

正文　本次按原正文块号复核。

正文　逐字定位与判断是否正确分别核算。

唯一回指　23 次文字引用通过，1 次图像引用按图块及文件指纹通过，0 次未通过。多项共用一处时分别计次。

各行列出原回执的用量和费用。合计只计入本次新增。

| 阶段 | 来源 | 模型 | 输入 tokens | 输出 tokens | 费用 |
|---|---|---|---|---|---|
| 编号 V1 | 历史回执 · Batch | gpt-6.2-sol / medium | 4299（缓存读 3729、写 567） | 1201 | <span title="$0.0069032">&lt;$0.01</span> |
| V3 引言立靶 | 历史回执 · Batch | gpt-6.2-sol / medium | 983（缓存读 0、写 0） | 468 | <span title="$0.003323">&lt;$0.01</span> |
| V3 正文四项 | 历史回执 · Batch | gpt-6.2-sol / medium | 16935（缓存读 1658、写 15274） | 1802 | <span title="$0.0281884">$0.03</span> |
| 合计（本次新增） | — | — | 0（缓存读 0、写 0） | 0 | <span title="$0">&lt;$0.01</span> |

</details>

<details><summary>公开评分标准与实证依据</summary>

### 一、我们测什么

本报告不评文采、排版或修辞包装，只看引言的主张和正文兑现承诺的证据。

**引言四项打分（0–16 分）**　只凭引言原句，看同一条核心主张能否经得起推敲。

- **① 前作推进**　比最接近的前作实质多做到了什么？
- **② 作用机制**　为什么这个改动能解决旧限制？
- **③ 证据匹配**　引言给出的结果能支撑主张所说的范围吗？
- **④ 问题分量**　谁被旧限制卡住，解决后能带来多大收益？

单轮每项 0–4 分，0.5 分一档，四项等权相加，满分 16。2 分是合格的常规推进，3 分要有原句可证的实质亮点，4 分留给罕见的边界突破。四项各得 2 分即 8/16，顶会录用稿均值为 7.86/16。

展开每项建议下的「本项 0–4 分判定标准」可对照本稿档位。半分要说清哪里超出低档、离高档还缺哪一环。

**正文四轴核查（4 档风险清单，不扣总分）**　全文模式对照引言承诺，检查跨设置与消融、推导与设计严谨性、基线公平性与隐性代价、证据与承诺匹配度。每条发现按“高风险 / 次要提醒 / 主文未展开 / 未见缺口”分级，并给出核查动作。

### 二、我们怎么评

1. **去敏、编号，认出即弃权**　默认在本机移除首页署名与单位、致谢和参考文献，遮盖邮箱和项目链接。只送评去敏后的编号文本（I 为引言，B 为正文）。模型自报认出特定论文时，该轮弃权并标缺测。
2. **固定配置，只读引言**　gpt-6.2-sol 使用 medium 推理强度和冻结的 V1 量表，看不到正文。每轮锁定一条核心主张，先写四项保留意见，再逐项选原句、写理由、定档。自称“首次”或“SOTA”、堆砌跑分都不加分。v1.2.0 独立评 4 轮，至少 3 轮有效才取均值，否则标记缺测。代表轮是四维距均值最近的一轮，提供原句与改写建议。某维跨 2 分线或极差 ≥1 分时显示边界提示。旧版报告保留其单轮分数。
3. **独立核查正文**　另从引言提取 1–3 条核心承诺，每条绑定原句。正文读者对照承诺逐轴核查，看不到引言分数。
4. **程序核验，未通过就标缺测**　每条文字引文须在去敏文本中逐字、唯一定位到编号段落和字符区间。引言整段选句可含脱敏替换符，去掉标记后仍须有正文文字。引言承诺及正文自由短引（含扩展）须避开脱敏替换符。半分须另附一句说明。③须标出主张范围的引文，得 2 分及以上还须引结果。程序核查说明格式和引文编号。模块各自核验，失败就注明缺测原因，不补写。若引言输入未过检查，正文也无法核查。

### 三、凭什么认为有效

#### 1. 用匿名初稿区分顶会录用与拒稿

**仅凭引言四项就排对 72.3%**　往届 ICLR、NeurIPS 的匿名初稿按同届配对，每对一篇录用稿和一篇拒稿。同一模型直接读全文排对 71.2%，直接读引言排对 66.9%，均低于引言四项。录用稿在前算排对，同分算对一半，随机猜测为 50%。

已弃用的四项正文风险加总法排对 65.4%，另一种正文综合评分排对 67.1%，两者均低于引言四项。可修笔误也不该拉低整稿分数，因此正文只列核查清单，不扣引言总分。

**四种评分方法把录用稿排在前面的比例**

| 评分方法 | 排对比例 |
|---|---|
| 引言四项（本报告） | 72.3% |
| 直接读全文打分 | 71.2% |
| 直接读引言打分 | 66.9% |
| 正文风险加总（旧版） | 65.4% |
| 随机猜测 | 50% |

四种方法均有有效评分的历史匿名稿共 111 篇，组成 420 对同届录用稿与拒稿。

#### 2. 用参考样本检验分数梯度

同一模型评分时，顶会录用稿的均值为 7.86 分，高于拒稿的 6.78 分。2023–2025 年已发表论文按场所分档后，均值逐档降低（CCF-A 8.24 → CCF-B 7.71 → CCF-C 7.19 → 目录外 6.16）。各组均使用上述引言评分模型和量表。只有四项齐全才计入篇数和均值（满分 16）。

| 参考组 | 有效篇数 | 总分均值 | 样本来源 |
|---|---|---|---|
| 顶会录用稿 | 254 | 7.86 | ICLR、NeurIPS 往届匿名初稿（两批历史盲测合并样本）。 |
| 顶会拒稿 | 78 | 6.78 | ICLR、NeurIPS 往届匿名初稿（两批历史盲测合并样本）。 |
| CCF-A | 27 | 8.24 | 2023–2025 年已发表论文的引言。 |
| CCF-B | 29 | 7.71 | 2023–2025 年已发表论文的引言。 |
| CCF-C | 29 | 7.19 | 2023–2025 年已发表论文的引言。 |
| 目录外 | 28 | 6.16 | 2023–2025 年已发表论文的引言。 |

- **首屏“高于 XX%”与前 10% 门槛**　历史参考组单轮总分每 0.5 分一档，首屏按本稿实际总分统计严格低于它的录用稿，同分另列。第 90 百分位 9.5/16 就是前 10% 的分数门槛。254 篇中有 211 篇严格低于它，另有 19 篇同分，因此拿到 9.5 分显示“高于 83.1%”。
- **CCF 各档样本量**　每档送评 30 篇。被模型认出、文本异常或引文未过核验的稿件不计入均值。各档样本较小且跨学科，差异受抽样影响，只作大致参照。

#### 3. 独立抽查原句能否支撑判断

报告所列的文字引文全部经过程序逐字定位。另请一个独立模型抽查「单看所引原句，能否支持这条判断？」

**抽查中，所引原句能支撑判断的比例**

| 判断来源 | 获原句支持的比例 |
|---|---|
| 引言单项评分 | 90.6% |
| 正文风险判断 | 89.0% |
| 直接读引言给总分 | 12.5% |

按「获原句支持的条数 / 抽查条数」计，引言单项评分 174/192，正文风险判断 170/191，直接读引言给总分 6/48。三组抽查对象和分母不同。

所引原句支持了 90.6% 的引言单项评分和 89.0% 的正文风险判断。直接读引言给总分的一组为 12.5%。引言评分和正文核查中，仍有约一成判断的推理可能偏牵强。报告保留全部所引原句，可逐条展开核实。

### 四、已知边界与使用注意

- **四轮复评仍须回看原句**　200 篇独立留出初稿上，95% 单篇总分误差半宽从单轮 1.09 分降至四轮 0.47 分，跳分 ≥1 分从 26.2% 降至 1.7%。约半数稿件至少一维触发边界提示，两组四轮均分的三档硬伤建议仍有 14.2% 翻转，补稿档次须由作者结合原句复核。
- **适用于引言写作结构自查与改稿线索**　留出集同届录拒排对率 64.4%，高于随机。Oral 与 Poster 的排对率为 43.0%，未能区分两档。与早期人类审稿均分的届内相关为 −0.011。仅凭引言无法核查正文实验强度、推导假设或外部新颖性，也不能预测录用或替代全文评审。
- **不能换算成录用概率，也不擅长细分录用稿内部档次**　引言四项在录用与拒稿配对中排对 72.3%。换用 gpt-6.2-astra 按同一量表评 ICLR 2026 的 252 篇匿名稿，口头报告（Oral）排在海报（Poster）前面的配对占 60.8%。两次测试的模型和比较对象不同，群体统计无法换算成单篇稿件的录用概率。
- **评测、资源或理论稿的「② 作用机制」容易偏低**　这几类工作往往不以提出新方法或新模块为主。先看该项具体对哪一点有保留，不必因一项低分担心整篇稿件。
- **正文“高风险”有时会放大可修问题**　符号笔误或表述瑕疵也可能被标为高风险。请回到所引原文，按核查动作判断是否影响核心主张。

</details>
