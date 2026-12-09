# 作者改稿报告

稿件 6739e450e2e711dd08d124c8

## 引言四项改稿建议

### 引言排序分　8.5 / 16

四项原分等权相加。

核心主张　在基于高斯过程的局部贝叶斯优化中，直接寻找后验下最可能下降的方向，而不是先降低梯度不确定性再沿期望梯度所指示的方向更新，能在引言所测的合成与真实函数上改善优化表现。

### 1. 相对最接近前作的推进　2 / 4

保留意见　闭式解使算法能直接求取后验下降概率最大的方向，但引言未表明它在可比条件下去掉了前作完成局部优化所必需的输入或根本代价。

改写建议　用同一组观测说明前作怎样选方向、本文改用什么准则，以及这会在哪种后验下改变移动方向。

> **I0007 · 字符 0–263**　\[13\], where a Gaussian process \(GP\) is used to model the objective function, and observations are designed to alternate between minimizing the uncertainty in the gradient of the objective at a given location, then moving in the direction of the expected gradient.

> **I0010 · 字符 0–180**　Further and perhaps surprisingly, the expected gradient is not necessarily the direction maximizing the probability of descent - in fact, these directions can be nearly orthogonal.

> **I0014 · 字符 0–173**　To this end, we derive a closed-form solution for the direction of most likely descent at a given location in the input space under a GP belief about the objective function.

> **I0017 · 字符 0–234**　We demonstrate empirically that, across many synthetic and real-world functions, our method outperforms the aforementioned prior realization of this framework and is competitive against other, significantly more complicated baselines.

### 2. 机制为何解决限制　2.5 / 4

保留意见　引言说明相同的梯度不确定性不意味着相同的下降概率，但没有用对照检验直接针对下降概率是否正是优化表现改善的原因。

改写建议　把选择下降方向和挑选下一观测点分开写，各说明它改变哪个量。

> **I0007 · 字符 0–263**　\[13\], where a Gaussian process \(GP\) is used to model the objective function, and observations are designed to alternate between minimizing the uncertainty in the gradient of the objective at a given location, then moving in the direction of the expected gradient.

> **I0009 · 字符 0–170**　Specifically, it turns out that beliefs about the gradient with identical uncertainty may nonetheless have different probabilities of descent along the expected gradient.

> **I0010 · 字符 0–180**　Further and perhaps surprisingly, the expected gradient is not necessarily the direction maximizing the probability of descent - in fact, these directions can be nearly orthogonal.

> **I0012 · 字符 0–175**　With this insight, we propose a scheme for local Bayesian optimization that alternates between identifying the direction of most likely descent, then moving in that direction.

### 3. 核心主张与证据的匹配　2 / 4

保留意见　引言报告了合成与真实函数上的比较结果，但没有交代函数范围、评估预算或噪声条件，也没有说明一步下降概率的上界何时足以代表实际局部优化表现。

改写建议　把“表现更好”落实到具体任务与查询预算，并点明至少一个曲线落后的情形。

> **I0007 · 字符 0–263**　\[13\], where a Gaussian process \(GP\) is used to model the objective function, and observations are designed to alternate between minimizing the uncertainty in the gradient of the objective at a given location, then moving in the direction of the expected gradient.

> **I0014 · 字符 0–173**　To this end, we derive a closed-form solution for the direction of most likely descent at a given location in the input space under a GP belief about the objective function.

> **I0015 · 字符 0–140**　We then design a corresponding closed-form acquisition function that optimizes \(an upper bound of\) the one-step maximum descent probability.

> **I0017 · 字符 0–234**　We demonstrate empirically that, across many synthetic and real-world functions, our method outperforms the aforementioned prior realization of this framework and is competitive against other, significantly more complicated baselines.

### 4. 问题分量与推进杠杆　2 / 4

保留意见　引言列举了多类昂贵黑箱优化任务，但只报告函数上的相对优化表现，没有展示此前不可行的下游工作如今在何种条件下可行。

改写建议　说明哪些昂贵的目标函数受查询次数限制，以及在这些任务上节省了何种评估。

> **I0001 · 字符 0–288**　The optimization of expensive-to-evaluate, high-dimensional black-box functions is ubiquitous in machine learning, science, engineering, and beyond; examples range from hyperparameter tuning \[16\] and policy search in reinforcement learning \[2, 6\], to configuring physics simulations \[10\].

> **I0002 · 字符 0–192**　High-dimensional global optimization faces an inherent difficulty stemming from the curse of dimensionality, as a thorough exploration of the search space becomes exponentially more expensive.

> **I0003 · 字符 0–137**　It is more feasible to seek to locally optimize these high-dimensional objective functions, as we can then sidestep this inherent burden.

> **I0017 · 字符 0–234**　We demonstrate empirically that, across many synthetic and real-world functions, our method outperforms the aforementioned prior realization of this framework and is competitive against other, significantly more complicated baselines.

## 正文风险自查清单

以下问题供作者和编辑回查原稿。高风险项列出需要验证的条件，排序分只取自引言。

引言承诺　The posterior expected gradient need not align with the direction that maximizes the probability of descent; the two directions can be nearly orthogonal.

> **A004 · 字符 34–126**　the expected gradient is not necessarily the direction maximizing the probability of descent

引言承诺　The proposed optimizer has a closed-form direction of most likely descent and a closed-form acquisition function that optimizes an upper bound on the one-step maximum descent probability.

> **A005 · 字符 189–313**　a corresponding closed-form acquisition function that optimizes \(an upper bound of\) the one-step maximum descent probability

引言承诺　The method outperforms the prior local Bayesian optimizer and is competitive with more complicated baselines.

> **A005 · 字符 484–561**　our method outperforms the aforementioned prior realization of this framework

### 跨设置与消融

**次要提醒（行文澄清或笔误修补即可）**

消融的三个任务都选自完整方法胜过 GIBO 的情形。落后时两个组件各起什么作用？

核查动作　交代选任务的规则；可在一个落后任务重复消融，或明确消融结论仅覆盖优势任务。

> **B0117 · 字符 73–113**　on three tasks that MPD outperforms GIBO

### 推导与设计严谨性

**次要提醒（行文澄清或笔误修补即可）**

最可能下降方向的唯一性是否要求梯度均值非零？

核查动作　在命题旁写明均值和协方差条件，再单列零均值时方向并列的边界情形。

> **B0045 · 字符 315–371**　the unique \(up to scaling\) most likely descent direction

### 基线公平性与隐性代价

**未发现明显缺口**

每种算法是否从同一组起点重复运行？正文明确说明各算法共享起点，重复十次。

核查动作　保留这条设置；在主要比较表的说明中指回该段。

> **B0098 · 字符 476–544**　we run each algorithm ten times from the same set of starting points

**主文未展开该补充细节**

主文把复现实验的代码、数据和说明指向补充材料。仅从本文还无法复核全部调参流程。

核查动作　标出补充材料内的文件名及参数表，分别列出各方法调参预算与单次查询开销。

> **B0154 · 字符 40–153**　instructions needed to reproduce the main experimental results \(either in the supplemental material or as a URL\)?

### 证据与承诺匹配度

**次要提醒（行文澄清或笔误修补即可）**

33D Hopper 图中后段蓝线低于多条基线。引言的比较是否限定了任务和预算？

核查动作　分别报告早期查询收益与最终回报，并以 Hopper 标出优势的适用边界。

> **B0105 · 原图 579926d31fa8**　33D Hopper

<details><summary>技术审计与回执</summary>

引言匿名检查　已核对归档门禁与来源。完整度　已核对归档门禁与来源。

已绑定归档匿名稿与材料门禁。分项及保留意见取自原答；样板的中文改写建议和核查问句由编辑整理。

正文匿名检查　已核对归档门禁与来源。完整度　已核对归档门禁与来源。

同版全文及其配图已通过历史材料门禁。本次按原正文块号复核。逐字定位与判断是否正确分别核算。

唯一回指　23 次文字引用通过，1 次图像引用按图块及文件指纹通过，0 次未通过。多项共用一处时分别计次。

本次新增　输入 0 tokens，输出 0 tokens，费用 $0。

编号 V1 · 历史回执 · gpt-6.2-sol Batch / medium　输入 4299（含缓存读 3729、写 567），输出 1201 tokens，用量折合 $0.0069032。

V3 引言立靶 · 历史回执 · gpt-6.2-sol Batch / medium　输入 983（含缓存读 0、写 0），输出 468 tokens，用量折合 $0.003323。

V3 正文四项 · 历史回执 · gpt-6.2-sol Batch / medium　输入 16935（含缓存读 1658、写 15274），输出 1802 tokens，用量折合 $0.0281884。

</details>
