# 四项引言量表的历史分布体检

24 篇 ICLR 2023 历史研发稿中，20 篇可以计分。总分出现 5 个取值，52/190 对打平（27.4%）。

## 各项分布

| 项目 | 0 分 | 1 分 | 2 分 | 3 分 |
|---|---:|---:|---:|---:|
| 相对前作的推进 | 0 | 0 | 1 | 19 |
| 机制如何解决限制 | 0 | 1 | 5 | 14 |
| 主张与依据 | 0 | 0 | 14 | 6 |
| 问题分量与推进杠杆 | 0 | 0 | 8 | 12 |

## 总分与平局

| 总分 | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 篇数 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 5 | 1 | 9 | 4 |

总分范围 8–12，中位数 11，样本标准差 1.24。最常见的三个总分合计 18/20 篇。平局分母只计两篇不同有效稿组成的全部无序对。

同一批读数只加前三项时有 50/190 对平局（26.3%），再加第④项变为 52/190 对（27.4%）。这个核对只描述第四项对已有分数的作用。

## 原句与格式

按全部 24 篇计算，收到 24 份答卷，格式通过 24 份。177/177 段引文能在匿名引言中逐字符唯一定位；24 篇的全部引文通过。读者标为认出 4 篇、不可用 4 篇，两者重合 4 篇。其余有效稿的四项分数均进入分布。

## 问题分量的逐篇例子

### 让循环网络按事件稀疏更新　2 分

> our dynamic activity-sparsity mechanism can be applied to any RNN architecture.
> The sparsity of the backward-pass overcomes one of the major roadblocks in using large recurrent models, which is having enough computational resources to train them.

逐步传播全部激活值是循环模型共有的开销，稀疏反向计算让训练大型循环模型的研究者有机会降低每次参数更新的成本。

核对时另定位的引言原文

> Our focus, in this paper, is exclusively on using activity-sparsity to increase the efficiency of RNNs, specifically the GRU.

2 分合适。作者将大循环模型的训练资源列为共同限制，也给出了更新计算量随事件数变化的主张。引言把本文具体工作限定在 GRU，对其他架构的延伸仍是设想。“任何 RNN”这几个字没有换来满分。 [原投稿记录](https://openreview.net/forum?id=lJdOlWg8td)

### 让多层优化工具跑到原有工具难以支持的规模　3 分

> As a result, gradient-based MLO research built upon these libraries has been largely limited to simple bilevel optimization and small-scale setups.
> users can easily try out different best-response Jacobian algorithms & system features (right) via Config in a modular manner.

手写跨层导数和反复前向、反向计算共同限制了多类梯度优化实验；同一套按依赖图求导的机制可用于不同层级结构，研究者也能只改一行代码就比较雅可比算法，引言报告了多个基准上的实际比较和 BERT-base 上的运行实例。

核对时另定位的引言原文

> Finally, we showcase the scalability of BETTY to models with hundreds of millions of parameters by performing MLO on the BERT-base model with the help of BETTY's systems support, which was otherwise infeasible.

3 分有引言依据。作者先交代旧工具主要卡在小规模双层优化，随后报告跨基准替换算法及 BERT-base 上的实际运行。读者圈出的第二条只说配置可以换；要独立核验这个满分，还应圈出 BERT-base 的结果句。 [原投稿记录](https://openreview.net/forum?id=LV_MeMS38Q9)

### 让图像对象表征跨场景复用　2 分

> the object-centric representations obtained by these models do not necessarily bind to object concepts
> we design zero-shot transfer learning experiments to show the generalization power of our model on unsupervised object-centric learning.

跨图像时槽与对象概念的对应关系可能改变，这会限制一类槽模型复用已学表征，而零样本迁移给出了检验这种复用能力的具体任务。

核对时另定位的引言原文

> serve as a general plug-and-play module for a broader range of modalities where variants of Slot-Attention prosper.

2 分合适。不同图像中的槽位与对象概念未必对应，零样本迁移也是可检验的用途。文中报告了多个图像基准，但把跨更多模态的通用插件写成未来可能性。它没有交代进一步迁移的适用条件或具体结果。 [原投稿记录](https://openreview.net/forum?id=_-FN9mJsgg)

### 压缩图神经网络部署时常驻的训练图　3 分

> for applications when testing nodes are connected with the training nodes, such as semi-supervised node classification,
> In Table 1, we break down the serving space requirements for three public datasets

三个数据集的空间分解指出了共同瓶颈，尤其在 Reddit 上，仅训练节点特征就占 370.7 MB，而模型只占 7.6 MB；对需要从训练节点接收信息的在线预测服务，虚拟图使部署者能缩小必须驻留内存的数据，并沿用已有模型。

核对时另定位的引言原文

> By analyzing the error in forward propagation, we design a simple yet effective algorithm to construct a small virtual node set to replace the original huge training set for model serving.

3 分有引言依据。三个公开数据集用于定位部署瓶颈，Reddit 的训练节点特征占 370.7 MB，模型仅占 7.6 MB。作者还说明如何用小型虚拟节点集替换旧训练集。读者圈出的表格引导句能定位问题；压缩后的下游用途要靠引言的机制句才能查全。 [原投稿记录](https://openreview.net/forum?id=T-qVtA3pAxG)

## 使用判断

建议暂缓正式冻结。第一项 19/20 篇拿到 3 分，第二项 14/20 篇拿到 3 分，第四项只用到了 2、3 两档。现有四项可以找到真实瓶颈，也能压住泛化口号，但高档给得太容易，两个第四项满分例子还需回到同篇引言补足证据。若继续修订，优先把第一项的 2/3 分边界说清，并要求第四项满分的选句本身同时交代瓶颈和可核查的下游结果或一般条件。保留本批原分，下一次体检使用另批历史研发稿。

24 篇正选来自同一历史研发届，排除了参与本轮审稿归纳和原句案例的论文。这批样本只检验量表使用情况。正式效果须另行确认和盲测。

[四项完整细则](candidate.md) · [逐篇原答及原句](historical_pilot/papers.md) · [复现命令](reproduce.md)
