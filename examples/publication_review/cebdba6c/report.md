# 作者改稿报告

稿件 cebdba6ce62733ab532db9b9

## 引言四项改稿建议

### 引言排序分　6.5 / 16

四项原分等权相加。

核心主张　在近收敛、使用权重衰减的小批量 SGD 训练中，深层 ReLU 网络的权重矩阵具有低秩偏置，而且批量越小，学到的矩阵的秩倾向于越低。

### 1. 相对最接近前作的推进　2.5 / 4

保留意见　引言把低秩分析从网络顶部的线性层扩展到全网各层，但新旧结果分别针对带权重衰减的 SGD 和无正则化的梯度流，缺少可比条件下跨越旧边界的直接结果。

改写建议　把顶部线性层与全网各层能覆盖的情形并列，写出比较两项结果需要的训练条件。

> **I0047 · 字符 0–119**　A recent paper \(Le &amp; Jegelka, 2022\) analyzes low-rank bias in neural networks trained with GF \(without regularization\).

> **I0049 · 字符 0–234**　As a result, their analysis is only applicable under very specific conditions, such as when the data is linearly separable, and their low-rank analysis is limited to a set of linear layers aggregated at the top of the trained network.

> **I0046 · 字符 0–191**　It is not directly related to the mechanism described in this paper, which applies to all layers in the network but only in the presence of regularization and SGD unlike \(Timor et al., 2022\).

> **I0015 · 字符 0–137**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

### 2. 机制为何解决限制　1 / 4

保留意见　引言给出了近收敛条件和批量大小所对应的秩趋势，却没有解释随机更新与权重衰减如何共同产生这一趋势，也没有区分替代解释。

改写建议　在“小批量带来低秩偏置”后补上中间一步，说明哪个梯度量发生变化、怎样进入权重近似界。

②项参考　②项可用评测设计怎样区分备选解释、定理依靠什么条件或观测怎样排除混杂来说明。请勿为了提高这一项而虚构新机制。

> **I0010 · 字符 0–147**　This setting considers the case where SGD reaches a point in training where the expected update is small in comparison to the actual weights’ norm.

> **I0011 · 字符 0–182**　Our analysis is fairly generic: we consider deep ReLU networks trained with mini- batch SGD for minimizing a differentiable loss function with L2 regularization \(i.e., weight decay\).

> **I0015 · 字符 0–137**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

> **I0016 · 字符 0–127**　We theoretically demonstrate that when train- ing with smaller batch sizes, the rank of the learned matrices tends to decrease.

### 3. 核心主张与证据的匹配　2 / 4

保留意见　引言预告了有条件的理论结果和跨架构经验验证，但未说明“秩倾向于降低”的精确定义，也未报告足以隔离批量大小效应的关键对照。

改写建议　给出数值秩的定义，并区分定理保证的近似距离与实验中观察到的平均秩。

> **I0010 · 字符 0–147**　This setting considers the case where SGD reaches a point in training where the expected update is small in comparison to the actual weights’ norm.

> **I0011 · 字符 0–182**　Our analysis is fairly generic: we consider deep ReLU networks trained with mini- batch SGD for minimizing a differentiable loss function with L2 regularization \(i.e., weight decay\).

> **I0015 · 字符 0–137**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

> **I0016 · 字符 0–127**　We theoretically demonstrate that when train- ing with smaller batch sizes, the rank of the learned matrices tends to decrease.

### 4. 问题分量与推进杠杆　1 / 4

保留意见　结果直接推进了对非线性网络训练偏置的理解，但引言没有显示低秩偏置已改善泛化，或使原先不可行的下游工作变得可行。

改写建议　说明哪一种训练现象因此可解释；若尚未检验泛化收益，就把主张收在训练偏置内。

> **I0026 · 字符 0–200**　A prominent thread in the recent literature revolves around characterizing the implicit regularization of gradient-based optimization in the belief that this is key to generalization in deep learning.

> **I0043 · 字符 0–74**　\(2022\) showed that for ReLU networks, GF generally does not minimize rank.

> **I0046 · 字符 0–191**　It is not directly related to the mechanism described in this paper, which applies to all layers in the network but only in the presence of regularization and SGD unlike \(Timor et al., 2022\).

> **I0015 · 字符 0–137**　1, we demonstrate that training neural networks with mini-batch SGD and weight decay results in a low-rank bias in their weight matrices.

## 正文风险自查清单

以下问题供作者和编辑回查原稿。高风险项列出需要验证的条件，排序分只取自引言。

引言承诺　Near convergence, mini-batch SGD with weight decay biases learned weight matrices toward low rank.

> **A003 · 字符 549–600**　results in a low-rank bias in their weight matrices

引言承诺　Smaller mini-batches tend to produce lower-rank learned weight matrices; the introduction promises both a theoretical explanation and empirical validation.

> **A004 · 字符 50–126**　with smaller batch sizes, the rank of the learned matrices tends to decrease

引言承诺　Mini-batch update noise can persist even when the expected update is near zero: the introduction claims persistence under specified conditions for convolutional networks and even asymptotically for fully connected networks with weight decay and a batch size below the dataset size.

> **A005 · 字符 84–137**　SGD noise must always be present, even asymptotically

### 跨设置与消融

**次要提醒（行文澄清或笔误修补即可）**

低秩趋势跨了多种架构，但噪声实验换数据时是否也换了架构和批量大小？

核查动作　列出每组实验实际交叉了哪些数据和架构，将可外推范围写在结论旁。

> **B0607 · 字符 26–89**　We repeated the experiment in Fig. 4 for training the models on

### 推导与设计严谨性

**次要提醒（行文澄清或笔误修补即可）**

定理给的是权重到低秩矩阵的距离上界。哪些训练时刻满足使上界有意义的条件？

核查动作　在定理后写明近收敛假设；给一个训练检查点的梯度范数和对应距离，或收窄经验解释。

> **B0079 · 字符 0–130**　The following theorem provides an upper bound on the minimal distance between the network’s weight matrices and low-rank matrices.

### 基线公平性与隐性代价

**次要提醒（行文澄清或笔误修补即可）**

固定其他超参数、按相同轮数结束，是否让不同批量大小经历了不同数量的更新？

核查动作　在比较表列出轮数和更新步数，把训练预算与训练拟合程度分开交代。

> **B0368 · 字符 97–143**　and leaving the other hyperparameters constant

> **B0608 · 字符 280–353**　in each setting to ensure that all models fit the training data perfectly

### 证据与承诺匹配度

**高风险（可能动摇核心主张，须重点核实）**

相邻训练轮的权重位移能否说明固定权重时小批量噪声仍存在？若两者不同，引言的渐近噪声承诺缺少直接测量。

核查动作　在同一检查点固定权重，分别报告跨批次的更新均值和方差；若已有证据只覆盖轮间位移，就据此改写主张。

> **B0365 · 字符 0–147**　Figure 4: Convergence of MLP-5-2000 trained on CIFAR10. In \(a\) we plot the averaged distance between the weight matrices at epoch t and epoch t + 1

> **B0145 · 字符 108–169**　any convergence point of SGD corresponds to the zero function

<details><summary>技术审计与回执</summary>

引言匿名检查　已核对归档门禁与来源。完整度　已核对归档门禁与来源。

已绑定归档匿名稿与材料门禁。分项及保留意见取自原答；样板的中文改写建议和核查问句由编辑整理。

正文匿名检查　已核对归档门禁与来源。完整度　已核对归档门禁与来源。

同版全文及其配图已通过历史材料门禁。本次按原正文块号复核。逐字定位与判断是否正确分别核算。

唯一回指　25 次文字引用通过，0 次图像引用按图块及文件指纹通过，0 次未通过。多项共用一处时分别计次。

本次新增　输入 0 tokens，输出 0 tokens，费用 $0。

编号 V1 · 历史回执 · gpt-6.2-sol Batch / medium　输入 5093（含缓存读 3729、写 1361），输出 1317 tokens，用量折合 $0.0084757。

V3 引言立靶 · 历史回执 · gpt-6.2-sol Batch / medium　输入 1664（含缓存读 0、写 1661），输出 480 tokens，用量折合 $0.00447925。

V3 正文四项 · 历史回执 · gpt-6.2-sol Batch / medium　输入 88160（含缓存读 1658、写 86499），输出 1993 tokens，用量折合 $0.11817465。

</details>
