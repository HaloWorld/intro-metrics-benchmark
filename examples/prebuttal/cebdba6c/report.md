# 作者改稿报告

稿件 cebdba6c · Schema v1.0.0 · 全文

**引言总分　6.5 / 16**

高于 13.8% 的顶会录用样本（35/254 篇，另有 12 篇同分）。

这是本稿引言分在录用样本中的位置，不是录用概率。

## 核心主张

> 在近收敛、使用权重衰减的小批量 SGD 训练中，深层 ReLU 网络的权重矩阵具有低秩偏置，而且批量越小，学到的矩阵的秩倾向于越低。

## 优先改动 Top 3

正文发现 1 项高风险问题，请先核实

高风险 1 · 次要提醒 3

1. [相邻训练轮的权重位移能否说明固定权重时小批量噪声仍存在？](#risk-promise_match-1)　高风险 · 证据与承诺匹配度
2. [④ 问题分量 1/4](#intro-leverage)　比录用均值低 0.98
3. [② 作用机制 1/4](#intro-mechanism)　比录用均值低 0.87

<details><summary>引言四项得分与参考均值</summary>

| 参考组 | 篇数 | 前作推进 | 作用机制 | 证据匹配 | 问题分量 | 总分 |
|---|---|---|---|---|---|---|
| 本稿 | 1 | 2.5 | 1 | 2 | 1 | 6.5 |
| 顶会录用均值 | 254 | 2.20 | 1.87 | 1.81 | 1.98 | 7.86 |
| 顶会拒稿均值 | 78 | 1.88 | 1.62 | 1.42 | 1.86 | 6.78 |
| CCF-A | 27 | 2.15 | 2.09 | 2.06 | 1.94 | 8.24 |
| CCF-B | 29 | 2.19 | 1.90 | 1.55 | 2.07 | 7.71 |
| CCF-C | 29 | 2.02 | 1.93 | 1.31 | 1.93 | 7.19 |
| 目录外 | 28 | 1.62 | 1.50 | 1.14 | 1.89 | 6.16 |

</details>

## 引言四项改稿建议

<a id="intro-advance"></a>

### ① 相对最接近前作的推进　2.5 / 4

比录用均值高 0.30

**主要保留**　引言把低秩分析从网络顶部的线性层扩展到全网各层，但新旧结果分别针对带权重衰减的 SGD 和无正则化的梯度流，缺少可比条件下跨越旧边界的直接结果。

**改写建议**　把顶部线性层与全网各层能覆盖的情形并列，写出比较两项结果需要的训练条件。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 只有新颖性口号，或所称新增能力与引言自己的陈述矛盾。 |
| 1 分 | 知道作者改了什么，但最近的有关方法或同条件下的差异缺一环。 |
| 2 分 | 与相关前作在可比设定下说清楚具体变化。同范式的常规改进、组件替换、只提高局部指标或效率，一律止于 2 分。 |
| 2.5 分（本稿） | 已满足 2 分条件，且原句有进一步的证据；距 3 分还差一个能具体指出的环节。 |
| 3 分 | 引文同时交代可辨认的前作、它完成任务必须依赖的硬前提或根本代价（或它实质做不到的任务）、以及本文在可比设定下实际去掉该条件或代价、或完成了这件事的结果。新的内部步骤、同一任务跑得更好或更快，都不能单独满足这一级。 |
| 4 分 | 交代此前一类方案的共同边界、适用条件以及新旧在可比条件下的结果；跨过该边界后，有原来不可行的一类能力、被推翻的一般结论或量级上的可行性变化。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0047**　A recent paper \(Le &amp; Jegelka, 2022\) analyzes low-rank bias in neural networks trained with GF \(without regularization\).

> **I0049**　As a result, their analysis is only applicable under very specific conditions, such as when the data is linearly separable, and their low-rank analysis is limited to a set of linear layers aggregated at the top of the trained network.

> **I0046**　It is not directly related to the mechanism described in this paper, which applies to all layers in the network but only in the presence of regularization and SGD unlike \(Timor et al., 2022\).

> **I0015**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-mechanism"></a>

### ② 机制为何解决限制　1 / 4

比录用均值低 0.87

**主要保留**　引言给出了近收敛条件和批量大小所对应的秩趋势，却没有解释随机更新与权重衰减如何共同产生这一趋势，也没有区分替代解释。

**改写建议**　在“小批量带来低秩偏置”后补上中间一步，说明哪个梯度量发生变化、怎样进入权重近似界。

②项可用评测设计怎样区分备选解释、定理依靠什么条件或观测怎样排除混杂来说明。请勿为了提高这一项而虚构新机制。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 只有模块名、目标或口号，或所述作用方向与主张相冲突。 |
| 1 分（本稿） | 改动和预期效果都提到了，连接两者的关键环节仍空着。 |
| 2 分 | 旧限制、改变的环节和预期作用能连成一条链；常规机制把设计解释通顺即可。 |
| 3 分 | 说全旧限制如何产生、所改环节、作用结果。还须解释为何这条链绕开一项具体的核心权衡，或给出能把所称机制与一个具体替代解释区分开的关键对照。 |
| 4 分 | 具备 3 分的机制链，进一步点明偏离常规预期的关键原因；再用能区分两种解释的结果、必要性论证或反例说明为什么偏偏这个环节决定结果。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0010**　This setting considers the case where SGD reaches a point in training where the expected update is small in comparison to the actual weights’ norm.

> **I0011**　Our analysis is fairly generic: we consider deep ReLU networks trained with mini- batch SGD for minimizing a differentiable loss function with L2 regularization \(i.e., weight decay\).

> **I0015**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

> **I0016**　We theoretically demonstrate that when train- ing with smaller batch sizes, the rank of the learned matrices tends to decrease.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-support"></a>

### ③ 核心主张与证据的匹配　2 / 4

比录用均值高 0.19

**主要保留**　引言预告了有条件的理论结果和跨架构经验验证，但未说明“秩倾向于降低”的精确定义，也未报告足以隔离批量大小效应的关键对照。

**改写建议**　给出数值秩的定义，并区分定理保证的近似距离与实验中观察到的平均秩。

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

> **I0010**　This setting considers the case where SGD reaches a point in training where the expected update is small in comparison to the actual weights’ norm.

> **I0011**　Our analysis is fairly generic: we consider deep ReLU networks trained with mini- batch SGD for minimizing a differentiable loss function with L2 regularization \(i.e., weight decay\).

> **I0015**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

> **I0016**　We theoretically demonstrate that when train- ing with smaller batch sizes, the rank of the learned matrices tends to decrease.

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="intro-leverage"></a>

### ④ 问题分量与推进杠杆　1 / 4

**最弱项** · 比录用均值低 0.98

**主要保留**　结果直接推进了对非线性网络训练偏置的理解，但引言没有显示低秩偏置已改善泛化，或使原先不可行的下游工作变得可行。

**改写建议**　说明哪一种训练现象因此可解释；若尚未检验泛化收益，就把主张收在训练偏置内。

<details><summary>本项 0–4 分判定标准</summary>

| 分档 | 标准 |
|---|---|
| 0 分 | 只有重要性、首创或榜单口号，看不到谁受到什么限制。 |
| 1 分（本稿） | 说出具体不便，谁被卡住、后果或改善怎样传到使用者，至少一环仍只靠猜。 |
| 2 分 | 具体痛点、受影响对象和直接改善连得起来；收益局限于当前任务、实现或一组相近条件。 |
| 3 分 | 选句合起来须交代哪类不同问题或使用者反复受到同一个具体瓶颈限制，以及推进后哪个可核查的下游结果已得到，或哪条明确的一般条件保证可以做到什么。列用途、预计会受益、同一任务上提分均不够。 |
| 4 分 | 具备 3 分的两环。还要在引文中同时给出旧约束曾使哪类有意义的下游工作不可行，如今为何或在什么条件下可行，以及实质不同场景的兑现或一条边界明确、能迁移到一类问题的保证。领域很大、提高幅度很大都不能单独成立。 |

半分须有超过低一档的原句证据，并指出上档尚缺的一环。

</details>

<details><summary>查看原文依据</summary>

> **I0026**　A prominent thread in the recent literature revolves around characterizing the implicit regularization of gradient-based optimization in the belief that this is key to generalization in deep learning.

> **I0043**　\(2022\) showed that for ReLU networks, GF generally does not minimize rank.

> **I0046**　It is not directly related to the mechanism described in this paper, which applies to all layers in the network but only in the presence of regularization and SGD unlike \(Timor et al., 2022\).

> **I0015**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

I=引言段 · B=正文段 · A=归档引言段

</details>

## 正文风险自查清单

<details><summary>本次正文核查对照的 3 条引言承诺</summary>

<a id="target-1"></a>

① Near convergence, mini-batch SGD with weight decay biases learned weight matrices toward low rank.

> **A003**　results in a low-rank bias in their weight matrices

I=引言段 · B=正文段 · A=归档引言段

<a id="target-2"></a>

② Smaller mini-batches tend to produce lower-rank learned weight matrices; the introduction promises both a theoretical explanation and empirical validation.

> **A004**　with smaller batch sizes, the rank of the learned matrices tends to decrease

I=引言段 · B=正文段 · A=归档引言段

<a id="target-3"></a>

③ Mini-batch update noise can persist even when the expected update is near zero: the introduction claims persistence under specified conditions for convolutional networks and even asymptotically for fully connected networks with weight decay and a batch size below the dataset size.

> **A005**　SGD noise must always be present, even asymptotically

I=引言段 · B=正文段 · A=归档引言段

</details>

<a id="risk-promise_match-1"></a>

### 相邻训练轮的权重位移能否说明固定权重时小批量噪声仍存在？

高风险（可能动摇核心主张，须重点核实） · 证据与承诺匹配度

若两者不同，引言的渐近噪声承诺缺少直接测量。

**核查动作**　在同一检查点固定权重，分别报告跨批次的更新均值和方差；若已有证据只覆盖轮间位移，就据此改写主张。

> **B0365**　Figure 4: Convergence of MLP-5-2000 trained on CIFAR10. In \(a\) we plot the averaged distance between the weight matrices at epoch t and epoch t + 1

> **B0145**　any convergence point of SGD corresponds to the zero function

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-robustness-1"></a>

### 低秩趋势跨了多种架构，但噪声实验换数据时是否也换了架构和批量大小？

次要提醒（行文澄清或笔误修补即可） · 跨设置与消融

**核查动作**　列出每组实验实际交叉了哪些数据和架构，将可外推范围写在结论旁。

> **B0607**　We repeated the experiment in Fig. 4 for training the models on

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-rigor-1"></a>

### 定理给的是权重到低秩矩阵的距离上界

次要提醒（行文澄清或笔误修补即可） · 推导与设计严谨性

哪些训练时刻满足使上界有意义的条件？

**核查动作**　在定理后写明近收敛假设；给一个训练检查点的梯度范数和对应距离，或收窄经验解释。

> **B0079**　The following theorem provides an upper bound on the minimal distance between the network’s weight matrices and low-rank matrices.

I=引言段 · B=正文段 · A=归档引言段

<a id="risk-comparators_cost-1"></a>

### 固定其他超参数、按相同轮数结束，是否让不同批量大小经历了不同数量的更新？

次要提醒（行文澄清或笔误修补即可） · 基线公平性与隐性代价

**核查动作**　在比较表列出轮数和更新步数，把训练预算与训练拟合程度分开交代。

> **B0368**　and leaving the other hyperparameters constant

> **B0608**　in each setting to ensure that all models fit the training data perfectly

I=引言段 · B=正文段 · A=归档引言段

<details><summary>技术审计与回执</summary>

稿件 cebdba6ce62733ab532db9b9

| 范围 | 匿名检查 | 完整度检查 |
|---|---|---|
| 引言 | 已核对归档门禁与来源 | 已核对归档门禁与来源 |
| 正文 | 已核对归档门禁与来源 | 已核对归档门禁与来源 |

引言　已绑定归档匿名稿与材料门禁。

引言　分项及保留意见取自原答；样板的中文改写建议和核查问句由编辑整理。

正文　同版全文及其配图已通过历史材料门禁。

正文　本次按原正文块号复核。

正文　逐字定位与判断是否正确分别核算。

唯一回指　25 次文字引用通过，0 次图像引用按图块及文件指纹通过，0 次未通过。多项共用一处时分别计次。

各行列出原回执的用量和费用。合计只计入本次新增。

| 阶段 | 来源 | 模型 | 输入 tokens | 输出 tokens | 费用 |
|---|---|---|---|---|---|
| 编号 V1 | 历史回执 · Batch | gpt-6.2-sol / medium | 5093（缓存读 3729、写 1361） | 1317 | <span title="$0.0084757">&lt;$0.01</span> |
| V3 引言立靶 | 历史回执 · Batch | gpt-6.2-sol / medium | 1664（缓存读 0、写 1661） | 480 | <span title="$0.00447925">&lt;$0.01</span> |
| V3 正文四项 | 历史回执 · Batch | gpt-6.2-sol / medium | 88160（缓存读 1658、写 86499） | 1993 | <span title="$0.11817465">$0.12</span> |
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
