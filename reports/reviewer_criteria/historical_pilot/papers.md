# 历史研发稿逐篇体检

论文顺序取自评分前锁定的名单。分数顺序为相对推进、机制、依据、问题分量。位置为匿名输入中的 Unicode 字符，左闭右开。

## Ai8Hw3AXqks

[原始投稿记录](https://openreview.net/forum?id=Ai8Hw3AXqks) · 引言指纹 `d5d5494998d24b38fb4667e3625e112a28fb114d6726e6a8e9024ed2f7976eca`

S5 用一个多输入多输出状态空间模型和时域并行扫描取代 S4 的多个独立模型与卷积核计算，在保持相同计算复杂度的同时，在长程任务上取得高准确率。

总分 缺测。认出论文是，引言不可用是。

**相对前作的推进　0 分**　我认出了这篇具体论文，按规则整篇记为缺测。四项的 0 均为必填整数占位，不计分。

> First, S5 uses one multi-input, multi-output (MIMO) SSM in place of the bank of many independent SISO SSMs in S4.

位置 [2179, 2292]。

**机制如何解决限制　0 分**　引文定位了并行扫描省去卷积核计算的解释，本项随整篇记为缺测。

> Second, S5 uses an efficient and widely implemented parallel scan.

位置 [2293, 2359]。

> This removes the need for the convolutional and frequency-domain approach used by S4, which requires a non-trivial computation of the convolution kernel.

位置 [2360, 2513]。

**主张与依据　0 分**　引文定位了长程任务的两项实测结果，本项随整篇记为缺测。

> with an LRA average of ${87.3}\%$ , and $\mathbf{{98.5}}\%$ accuracy on the most difficult Path-X task.

位置 [4232, 4335]。

**问题分量与推进杠杆　0 分**　引文指出不规则采样是这项改动影响的具体场景，本项随整篇记为缺测。

> can efficiently handle irregularly sampled observations (which is intractable with the convolution implementation of S4).

位置 [4008, 4129]。

## IloMJ5rqfnt

[原始投稿记录](https://openreview.net/forum?id=IloMJ5rqfnt) · 引言指纹 `4189a47ee9c893196ad860065ab2b8c9f9e38002a913fc448ba81e3faa1c0241`

在图像复原中，交替使用密集窗口注意力和稀疏网格注意力，可以保留局部像素间的交互，同时让相距更远的像素直接交互。

总分 缺测。认出论文是，引言不可用是。

**相对前作的推进　0 分**　我认出了这篇具体论文，按规则整篇记为缺测。四项的 0 均为整数栏位的占位值，不代表评分。

> At the same computational cost, the sparse attention block has stronger ability to compensate for the lack of global information.

位置 [4586, 4715]。

**机制如何解决限制　0 分**　整篇缺测，未评机制。

> Visibly, the token in our sparse attention block can learn relationships from farther tokens while the one in dense attention block of SwinIR cannot.

位置 [4436, 4585]。

**主张与依据　0 分**　整篇缺测，未评主张与依据的对应程度。

> As we can see, the image is divided into four groups and tokens in each group interact with each other.

位置 [4332, 4435]。

> We conduct extensive experiments on three image restoration tasks: image super-resolution, denoising, and JPEG compression artifact reduction.

位置 [5702, 5844]。

**问题分量与推进杠杆　0 分**　整篇缺测，未评这项推进的影响范围。

> We propose the sparse attention to compensate the defect of mainly using dense attention in existing Transformer-based image restoration networks.

位置 [5032, 5178]。

## _CDixzkzeyb

[原始投稿记录](https://openreview.net/forum?id=_CDixzkzeyb) · 引言指纹 `e440acdd755fc133fec9c67dd9aca7a406ebfa9762a1b8dcae55d54fa9aa6feb`

在预训练的文本条件扩散模型中，控制交叉注意力图，可以让用户只改提示词就完成语义编辑，并在替换对象时保留原有构图。

总分 缺测。认出论文是，引言不可用是。

**相对前作的推进　0 分**　我认出了这篇具体论文，按规则整篇记为缺测。四项的 0 均为整数栏位占位，不代表评分。

缺少的证据为缺少独立盲评条件。

> Our approach constitutes an intuitive image editing interface through editing only the textual prompt, therefore called Prompt-to-Prompt.

位置 [3306, 3443]。

**机制如何解决限制　0 分**　引文定位作者对保留构图的机制解释，本项随整篇记为缺测。

缺少的证据为缺少独立盲评条件。

> while fixing the cross-attention maps, to preserve the scene composition.

位置 [2788, 2861]。

**主张与依据　0 分**　引文定位作者预告的局部编辑结果，本项随整篇记为缺测。

缺少的证据为缺少独立盲评条件。

> we demonstrate how to use these attention maps to obtain a local editing effect that accurately preserves the background.

位置 [3184, 3305]。

**问题分量与推进杠杆　0 分**　引文定位手工遮罩给文本编辑带来的具体障碍，本项随整篇记为缺测。

缺少的证据为缺少独立盲评条件。

> the masking procedure is cumbersome, hampering quick and intuitive text-driven editing.

位置 [1065, 1152]。

## lJdOlWg8td

[原始投稿记录](https://openreview.net/forum?id=lJdOlWg8td) · 引言指纹 `2a314aed054aba0fff618e834f85fe3a3fa6d41ccdd02b259796f689056dcf36`

在 EGRU 中，阈值事件触发单元间的更新，梯度更新也可以稀疏计算。在连续时间极限下，前向计算和参数更新的计算量都与事件数成正比，因此事件稀少时，推理和训练都能节省计算。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　常规 GRU 每一步都要传播所有单元的激活值，而 EGRU 在连续时间极限下让前向计算和参数更新都按实际事件数付出计算代价，事件越稀少，节省越多。

> propagating the activations of all the units in each time step is computationally inefficient

位置 [904, 997]。

> both the forward pass computation and the computation of parameter updates in the EGRU scales with the number of events (active units).

位置 [3383, 3518]。

**机制如何解决限制　3 分**　旧方法的开销来自逐步传播所有单元的激活值，EGRU 让越过阈值的发送事件触发接收单元更新，无事件时便可省去这次传播，并通过稀疏梯度更新把节省延伸到训练。

> units in the model can decide when to send updates to other units, which then trigger the update of receiving units.

位置 [2262, 2378]。

> We formulate the gradient updates of the network to be sparse using a novel method, extending the benefit of the computational savings to training time.

位置 [2589, 2741]。

**主张与依据　3 分**　理论结果给出了模型、极限条件和前后向计算共同遵循的复杂度关系，实验又报告了前后向都出现高稀疏性，对应了节省计算所需的条件。

> in the continuous time limit, both the forward pass computation and the computation of parameter updates in the EGRU scales with the number of events (active units).

位置 [3353, 3518]。

> We empirically show that EGRU exhibits high levels of activity-sparsity during both inference (forward pass) and learning (backward pass).

位置 [3683, 3821]。

**问题分量与推进杠杆　2 分**　逐步传播全部激活值是循环模型共有的开销，稀疏反向计算让训练大型循环模型的研究者有机会降低每次参数更新的成本。

缺少的证据为复杂度结论和实验都落在 EGRU 上，引言未说明其他循环架构在什么条件下也能让参数更新按事件数计算，或已有多大的模型因此能在给定资源下完成训练。

> our dynamic activity-sparsity mechanism can be applied to any RNN architecture.

位置 [3090, 3169]。

> The sparsity of the backward-pass overcomes one of the major roadblocks in using large recurrent models, which is having enough computational resources to train them.

位置 [4273, 4439]。

## _-FN9mJsgg

[原始投稿记录](https://openreview.net/forum?id=_-FN9mJsgg) · 引言指纹 `8e97823d33ef32318b1727e676833f83cb9f526b883af50b9be5646531e6fc8f`

在无监督对象中心学习中，用可学习的查询初始化 Slot-Attention，并用双层优化训练这些查询，可以改善对象表征学习，在合成图像和真实图像基准上超过既有方法。

总分 8。认出论文否，引言不可用否。

**相对前作的推进　2 分**　原版 Slot-Attention 每次采样得到槽初值，新方法直接学习初值，并报告在同一类图像任务上取得了更好的结果。

缺少的证据为引言没有说明在什么具体条件下，学习初值能让模型完成原方法做不到或需要额外代价才能完成的任务。

> instead of sampling from a learnable Gaussian distribution, we propose directly learning the slot initializations as queries.

位置 [3132, 3257]。

> BO-QSA achieves state-of-the-art results on several challenging synthetic and real-world image benchmarks

位置 [5147, 5252]。

**机制如何解决限制　2 分**　随机初始化让相似的槽在不同图像上竞争不同对象，作者让每个槽跨图像复用学到的查询，以减少这种歧义，再用直通梯度估计训练查询，使槽更有机会稳定地对应某类对象。

缺少的证据为引言提到做了消融，但没有说明是否固定训练方式、只改变槽初值来检验这条因果链，也没有解释直通估计为何能绕开递归求导的不稳定性。

> such randomness leads to undesired scenarios where slots with similar initializations compete for objects on different images.

位置 [2191, 2317]。

> With these learnable representations, we eliminate the ambiguous competitions between slots and provide a better chance for them to bind to specific object concepts.

位置 [3258, 3423]。

**主张与依据　2 分**　作者报告了与既有方法比较的结果，给出了约 10% 的提升，并把结果范围限定在无监督对象中心学习的合成图像和真实图像基准上。

缺少的证据为引言没有交代约 10% 对应哪项指标、哪个基线，以及哪些基准，因此无法判断各项比较是否都支持这一幅度。

> BO-QSA achieves state-of-the-art results on several challenging synthetic and real-world image benchmarks, outperforming previous methods by a large margin ( $\sim {10}\%$ improvement).

位置 [5147, 5332]。

**问题分量与推进杠杆　2 分**　跨图像时槽与对象概念的对应关系可能改变，这会限制一类槽模型复用已学表征，而零样本迁移给出了检验这种复用能力的具体任务。

缺少的证据为引言没有给出零样本迁移的源域、目标域和对照结果，也没有展示稳定的概念绑定如何带来迁移收益。

> the object-centric representations obtained by these models do not necessarily bind to object concepts

位置 [2054, 2156]。

> we design zero-shot transfer learning experiments to show the generalization power of our model on unsupervised object-centric learning.

位置 [4357, 4493]。

## LV_MeMS38Q9

[原始投稿记录](https://openreview.net/forum?id=LV_MeMS38Q9) · 引言指纹 `4af7366fef53b3d0483fe0e238f9b4de48b29ab36ba2c5f30fb602a5d0bf2c60`

BETTY 将多层优化问题的依赖关系表示成图，自动沿图计算梯度，并结合系统支持，使研究者能用同一套接口实现超过两层的优化程序，也能把多层优化用于 BERT-base 规模的模型。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　JAXopt 的 AID 接口不能自动处理一般的两层以上依赖，higher 又要求用户手写链式求导；在 BETTY 中，用户给出各优化问题及其依赖图后，库就能自动组合跨层导数。

> However, JAXopt fails to combine the chain rule with AID to support general MLO programs beyond a two-level hierarchy.

位置 [3263, 3381]。

> it facilitates implementation of MLO programs of arbitrary complexity while allowing a modular interface for diverse algorithmic and systems design choices.

位置 [5400, 5556]。

**机制如何解决限制　3 分**　原先用户要为每个层级结构手写雅可比矩阵的组合，BETTY 根据依赖图选取路径，反向遍历并逐步相乘；引言还把这一遍历顺序与求导复杂度从立方降到平方直接联系起来，其中 d 是最大子问题的维数。

> iteratively multiplying best-response Jacobians (defined in Section 2) through the chain rule while reverse-traversing specific paths of this dataflow graph.

位置 [4578, 4735]。

> it reduces the computational complexity of our automatic differentiation technique from $\mathcal{O}\left( {d}^{3}\right)$ to $\mathcal{O}\left( {d}^{2}\right)$

位置 [4800, 4960]。

**主张与依据　2 分**　引言报告了不同规模和复杂度的应用，并点名在系统支持下实际运行了 BERT-base，使大模型上的可行性有具体实例可查。

缺少的证据为没有点明哪个实验实际运行了超过两层的依赖图，也没有交代 BERT-base 在相同资源下使用哪种实现或关闭哪项系统支持就无法运行。

> We empirically demonstrate that BETTY can be used to implement an array of MLO applications with varying scales and complexities (Section 5).

位置 [5626, 5767]。

> performing MLO on the BERT-base model with the help of BETTY's systems support, which was otherwise infeasible.

位置 [6240, 6351]。

**问题分量与推进杠杆　3 分**　手写跨层导数和反复前向、反向计算共同限制了多类梯度优化实验；同一套按依赖图求导的机制可用于不同层级结构，研究者也能只改一行代码就比较雅可比算法，引言报告了多个基准上的实际比较和 BERT-base 上的运行实例。

> As a result, gradient-based MLO research built upon these libraries has been largely limited to simple bilevel optimization and small-scale setups.

位置 [3911, 4058]。

> users can easily try out different best-response Jacobian algorithms & system features (right) via Config in a modular manner.

位置 [2681, 2807]。

## T-qVtA3pAxG

[原始投稿记录](https://openreview.net/forum?id=T-qVtA3pAxG) · 引言指纹 `2339f75a6e0f299c417bd558dbeaf7db44edbc7c726a79c9b8f70289f869ba96`

当测试节点与训练节点相连时，用按前向传播误差构造的小型虚拟节点图替换原训练图和节点特征，可以在不改变已有 GNN 模型及其前向计算的条件下，减少推理所需的存储，同时只损失少量测试准确率。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　已有合成图方法缩小了训练用图，推理时仍需完整训练集；本文把替换推进到推理阶段，已有模型可以直接在小型代表图上做预测。

> but they still require the whole training set in the inference phase to achieve good performance.

位置 [3835, 3932]。

> Without changing the model and the forward pass, users can just replace the original training set by the small representative set

位置 [4563, 4692]。

**机制如何解决限制　3 分**　直接删点会丢失测试节点依赖的邻居信息，作者用加权聚类控制从训练节点传向测试节点的误差，再用低秩最小二乘拟合训练节点之间的传播，使有限存储下的虚拟图能兼顾这两条信息路径。

> the error in (1) can be bounded by a weighted kmeans objective,

位置 [5021, 5084]。

> the error in (2) can be minimized by solving a low-rank least-square problem to preserve consistency within a certain space constraint.

位置 [5091, 5226]。

**主张与依据　2 分**　引言报告了多个数据集上的压缩方法比较，也明确了要保住的是测试准确率，但没有把存储节省和准确率损失对应到同一个实验条件。

缺少的证据为缺少一个具体存储预算下的准确率对照，包括虚拟图相对完整图损失多少，以及其他压缩方法在相同预算下表现如何。

> to reduce the space requirement with small loss in testing accuracy.

位置 [4713, 4781]。

> We show on multiple datasets that the proposed method significantly outperforms alternative ways of compressing the serving graph.

位置 [5749, 5879]。

**问题分量与推进杠杆　3 分**　三个数据集的空间分解指出了共同瓶颈，尤其在 Reddit 上，仅训练节点特征就占 370.7 MB，而模型只占 7.6 MB；对需要从训练节点接收信息的在线预测服务，虚拟图使部署者能缩小必须驻留内存的数据，并沿用已有模型。

> for applications when testing nodes are connected with the training nodes, such as semi-supervised node classification,

位置 [872, 991]。

> In Table 1, we break down the serving space requirements for three public datasets

位置 [1742, 1824]。

## B73niNjbPs

[原始投稿记录](https://openreview.net/forum?id=B73niNjbPs) · 引言指纹 `c107fc617fdc765b2c704a1dd8c88aa10f5360d3b9a69b381aac4bee8747b4f4`

在不知道控制方程的情况下，DINO 能学习物理过程的演化规律，用于预测新序列，并能在不同于训练网格的位置和训练时段以外的时刻给出预测。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　引言点明了所比较的神经算子在训练和测试时必须固定传感器数量或位置，并说明 DINO 学到的演化规律可以用于另一种时空采样。

> the number and / or location of the sensors has to be fixed across train and test

位置 [1792, 1873]。

> it can be trained on any spatial and temporal discretization and applied to another.

位置 [3910, 3994]。

**机制如何解决限制　3 分**　旧方法在训练网格上学习各点的演化，DINO 则用隐式表示描述可在任意位置取值的空间场，让潜在状态按连续时间方程演化，因此改变查询位置或时刻时仍可沿用同一套演化规律。

> they only capture the dynamics on the train grid and cannot generalize outside it.

位置 [1341, 1423]。

> DINO embeds spatial observations into a small latent space via INRs; then it models continuous-time evolution by a learned latent Ordinary Differential Equation (ODE).

位置 [4008, 4175]。

**主张与依据　2 分**　引言报告了在新网格或新分辨率上仍能预测的结果，也说明多维 PDE 实验涵盖三类对照方法，但只汇总报告了比较结果。

缺少的证据为未说明在哪个 PDE 上怎样改变了测试网格或预测时段，也未给出同一条件下 DINO 与相应对照方法各自的预测表现。

> it generalizes to new grids or resolutions, predicts at arbitrary positions and handles sparse irregular grids or manifolds.

位置 [4742, 4866]。

> state-of-the-art performance v.s. prior neural PDE forecasters, representative of grid-based, operator and INR-based methods,

位置 [4927, 5052]。

**问题分量与推进杠杆　3 分**　自适应网格会改变采样位置，稀疏观测也难以提供固定的一组测点，而按坐标查询同一空间场的机制可用于这两类预测任务，其直接可检验的用途是在训练网格以外的位置给出预测。

> irregular observation grids that may evolve at train and test time as in adaptive meshing

位置 [2864, 2953]。

> Thanks to INRs' spatial flexibility, it generalizes to new grids or resolutions, predicts at arbitrary positions and handles sparse irregular grids or manifolds.

位置 [4705, 4866]。

## rmoMvptXK7M

[原始投稿记录](https://openreview.net/forum?id=rmoMvptXK7M) · 引言指纹 `88bb829f18a4191a9ec129af64f36c3812dfd4551d905d2488968574b09b938c`

在较低的计算预算下，RCGP 利用不同超参数设置的早期奖励曲线预测后续表现，把更多训练预算分给有希望的设置，从而在所测强化学习任务上取得优于基线的调参结果。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　传统扫描要花算力试验许多设置，种群训练要并行训练多个智能体，而作者报告，利用早期奖励筛选设置后，在低计算预算下也能取得领先的调参结果。

> computationally expensive hyperparameter sweeps, or population-based training which trains many agents in parallel

位置 [1067, 1181]。

> RGCP sets a new state of the art for optimizing RL hyperparameters in low compute budgets.

位置 [3006, 3096]。

**机制如何解决限制　3 分**　逐个等待候选设置显现后期表现会消耗训练预算；不同设置的奖励曲线形状相似，使算法可以从初期奖励估计后期表现，提前比较候选，再把算力集中给更有希望的设置。

> The method we propose exploits the fact that reward curves tend to have similar shapes.

位置 [1621, 1708]。

> exploits such predictions to allocate more budget to the most promising hyperparameter settings.

位置 [2733, 2829]。

**主张与依据　2 分**　引言交代了评测覆盖的算法、环境和基线数量，也报告了低预算下的领先结果，因此实验与主张直接对应。

缺少的证据为引言没有说明低预算具体是多少、各基线按什么口径计入计算成本，以及用什么指标判定调参结果领先。

> 5 popular RL methods (DDPG, A2C, PPO, SAC, TD3), 22 environments (OpenAI Gym: Mujoco, Atari, Classic Control), and 7 HPO baselines

位置 [2183, 2313]。

> RGCP sets a new state of the art for optimizing RL hyperparameters in low compute budgets.

位置 [3006, 3096]。

**问题分量与推进杠杆　3 分**　换环境往往就要重新调参，这项反复发生的开销限制了算力较少的实验室；作者报告的低预算调参结果覆盖五种算法和三类共二十二个环境，为这些实验室在多种任务上筛选超参数提供了依据。

> optimal hyperparameters are environment-specific and must be carefully tuned in order to yield strong performance.

位置 [669, 783]。

> 5 popular RL methods (DDPG, A2C, PPO, SAC, TD3), 22 environments (OpenAI Gym: Mujoco, Atari, Classic Control), and 7 HPO baselines

位置 [2183, 2313]。

## iV9Cs8s8keU

[原始投稿记录](https://openreview.net/forum?id=iV9Cs8s8keU) · 引言指纹 `06f0422b9d16c8e8640d4825d2d6e58fc002e7661c076d5c74dfb624dc201e75`

在每列仍只有一个非零元的 CountSketch 中，根据数据选择非零元的位置，可以避开随机位置造成的关键行碰撞。这能降低低秩近似误差，并在高杠杆行较少时，用更少的草图行数实现二阶优化所需的子空间嵌入。

总分 12。认出论文否，引言不可用否。

**相对前作的推进　3 分**　前作只能调整随机位置上的数值。引言给出了位置选择能改变什么的具体例子：当输入的前 d 行构成单位阵、其余行全为零时，随机放置非零元需要 Ω(d²) 个草图行才能保秩，恰当放置只用 d 行就能保留该子空间内所有向量的范数。

> However, the locations of the non-zero entries are held fixed throughout the entire training process.

位置 [2101, 2202]。

> in addition to learning the values of the non-zero entries, we learn the locations of the non-zero entries.

位置 [6092, 6199]。

**机制如何解决限制　3 分**　单位阵例子说明了旧方法卡在哪一步：两个独立方向一旦被随机分到同一个桶，之后怎样调数值都无法恢复丢失的秩。低秩近似方法按岭杠杆分数抽取代表行，让它们各占一桶，再按相似度放入其余行，从而在保持每列一个非零元的条件下避免代表行彼此碰撞。

> this follows by a birthday paradox argument.

位置 [2590, 2634]。

> assigning each of these sampled rows to a unique hash bucket

位置 [7031, 7091]。

**主张与依据　3 分**　低秩近似实验报告了相同草图大小下相对经典草图的误差降幅，也给出了相对既有学习方法的降幅。子空间嵌入定理则明确限定了高杠杆行的阈值和数量，并在相同误差与失败概率要求下，把行数上界对 d 的依赖从二次降到一次。

> For low-rank approximation, our methods reduce the errors by ${70}\%$ than classical sketches under the same sketch size, while we reduce the errors by ${30}\%$ than previous learning-based sketches.

位置 [8980, 9179]。

> if $A$ has at most $d$ polylog $\left( {1/\epsilon }\right) /{\epsilon }^{2}$ rows with leverage score at least $\epsilon /d$ .

位置 [8165, 8292]。

**问题分量与推进杠杆　3 分**　随机碰撞既会损失低秩近似所需的方向，也会推高二阶优化为保留子空间所需的草图行数。后一个用途有明确的矩阵适用条件和行数保证，引言还报告了学出高杠杆行位置后仍能得到准确草图的实验结果。

> the actual property of the sketch matrix we need is the subspace embedding property.

位置 [7512, 7596]。

> the indices of the rows of heavy leverage score can be learned and the induced $S$ is still accurate.

位置 [8485, 8586]。

## 2b2s9vd7wYv

[原始投稿记录](https://openreview.net/forum?id=2b2s9vd7wYv) · 引言指纹 `1a9d6744058d1248f098472a3eaed9465bdd41e77d466e603415a0ec7ed92cb8`

LOGICDP 能从少量已标注样本中学出逻辑规则，再用预算内的弱监督修正规则，为图推理模型生成训练数据。作者报告，这种做法在场景图和知识图谱实验中比通用弱监督基线有更好的泛化表现。

总分 9。认出论文否，引言不可用否。

**相对前作的推进　3 分**　以往的通用数据编程框架以一组标注函数为起点，LOGICDP 则能在只有少量已标注样本时，自动生成可用作标注函数的一阶逻辑规则。

> Compared to the existing domain-general DP frameworks (Ratner et al., 2016; 2017), LOGICDP utilizes the inductive logic programming technique

位置 [2289, 2430]。

> can automatically generate labeling functions in the form of first-order logic rules from a small labeled set;

位置 [2435, 2545]。

**机制如何解决限制　2 分**　人工成本来自预先标注大量训练样本，作者把监督用在学习和修正可重复应用的规则上，再由规则给更多样本生成标签。

缺少的证据为未说明在固定监督预算下，单独加入规则修正能否改善结果，因此难以区分自动生成规则与后续修正各自的作用。

> creating a sufficiently large training dataset manually can be expensive.

位置 [1853, 1926]。

> LOGICDP also employs a budget-aware framework that refines the functions through weak supervision from an oracle.

位置 [2546, 2659]。

**主张与依据　2 分**　引言给出了两类受测图数据、对照方法的类别和泛化表现的比较结果，能对应到生成训练数据后的图推理效果。

缺少的证据为未交代各方法是否使用相同数量的初始标注和相当的额外监督预算，也未说明用什么测试条件衡量泛化。

> we evaluate LOGICDP on scene graph and KG datasets together with several strong generic weakly-supervised methods,

位置 [3004, 3118]。

> which suggests that LOGICDP scales well with large graph datasets and generalizes better than the baselines.

位置 [3119, 3227]。

**问题分量与推进杠杆　2 分**　场景图和知识图谱推理都依赖预先整理的训练数据，自动生成标注函数为这两类任务提供了从少量标注扩充训练集的办法。

缺少的证据为跨两类图的实验报告了泛化优势，但未说明在各自任务上达到相当推理效果时能省下多少人工标注，因而对共同成本瓶颈的缓解程度仍难以核查。

> These graph reasoning methods rely on standard supervised training, where the model is fed with a fixed set of data that are curated beforehand.

位置 [1486, 1630]。

> we evaluate LOGICDP on scene graph and KG datasets together with several strong generic weakly-supervised methods,

位置 [3004, 3118]。

## 7L2mgi0TNEP

[原始投稿记录](https://openreview.net/forum?id=7L2mgi0TNEP) · 引言指纹 `b5624ebde969f27c6d1c8a55ce8e798f0e64938eff57546ed3f06c4cb14e7539`

GNN 中不同入度节点的特征在聚合后有明显的幅值差异。利用这种差异，在内存约束下为不同节点学习位宽和量化步长，可以大幅压缩 GNN，同时使准确率接近全精度模型。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　已有的 degree-quant 方法量化到 4 位时准确率下降 11.1%，而作者报告，允许不同节点使用不同位宽后，最高可达到 18.8 倍压缩，同时保持接近 FP32 的准确率。

> but causes a large accuracy drop, e.g., 11.1% accuracy drops when quantizing to 4 bits.

位置 [1554, 1641]。

> a compression ratio up to ${18.8}\mathrm{x}$ with negligible accuracy degradation compared to the full-precision (FP32) models.

位置 [5350, 5477]。

**机制如何解决限制　3 分**　聚合使不同入度节点需要表示的数值范围不同，统一区间要兼顾大值和小值的精度；分别学习步长和位宽，可以在内存约束下保留大幅值节点所需的范围，同时利用低度节点占多数这一特点节省位数。

> the higher the in-degree is, the larger the node features tend to be after aggregation.

位置 [2827, 2914]。

> which quantizes different nodes features with different learnable quantization parameters, including bitwidth and step size.

位置 [3560, 3684]。

**主张与依据　2 分**　引言把最高压缩比和相对 FP32 的准确率结果联系起来，也报告了所学位宽与拓扑有关，但这些结果还不能单独说明按节点分配精度带来了多少收益。

缺少的证据为未指明达到 18.8 倍压缩的数据集、模型及实际准确率降幅，也未交代在相同内存预算下与统一位宽量化的对照结果。

> Experiments demonstrate that we can achieve a compression ratio up to ${18.8}\mathrm{x}$ with negligible accuracy degradation compared to the full-precision (FP32) models.

位置 [5306, 5477]。

> the learned bitwidth is strongly related to the topology of the graph.

位置 [4903, 4973]。

**问题分量与推进杠杆　3 分**　节点特征的访存开销会拖慢大图推理，Reddit 的特征就占 534 MB；作者还分别报告了半监督任务最高 2.00 倍和图级任务 1.16 倍的推理加速，使压缩对实际运行的价值有了跨任务的检验。

> the nodes features size of Reddit is up to ${534}\mathrm{{MB}}$ , leading to high latency.

位置 [873, 963]。

> with a speedup up to ${2.00}\mathrm{x}$ in semi-supervised tasks, and obtains up to ${9.5}\%$ gains with a 1.16x speedup in graph-level tasks.

位置 [5615, 5757]。

## yYEb8v65X8

[原始投稿记录](https://openreview.net/forum?id=yYEb8v65X8) · 引言指纹 `55804ac04e009301f58565ef07490d6968f39b6501b6cc092bd0575b2707e39e`

在人脸皮肤的神经渲染中，按空间位置表示环境光的直接和间接照明，可以高效呈现随局部几何变化的光照效果，包括通常需要光线追踪才能表现的物体间反射。

总分 9。认出论文否，引言不可用否。

**相对前作的推进　3 分**　以 Neural-PIL 为例，旧表示给整个场景使用同一光照值；新表示在给定环境图时能区分采样位置，从而表达旧表示无法区分的局部间接照明。

> it is still a global illumination representation assuming the same value for the entire scene,

位置 [2721, 2815]。

> A novel volumetric lighting representation that accurately encodes the direct and indirect illumination positionally and dynamically given an environment map.

位置 [5376, 5534]。

**机制如何解决限制　2 分**　遮挡和周围物体的反射使各处收到的光不同，全场共用一个值会丢掉这种差异，而光照采样场为每个查询位置表示其周围的间接入射光。

缺少的证据为引言没有说明在保留局部光照精度时具体省去了哪些光线追踪计算，也没有预告固定材质与着色器、只替换光照表示的对照。

> illumination is subjected to shadows and indirect illumination bouncing off of objects in different locations in the scene.

位置 [2859, 2982]。

> indirect illumination (summary of all indirect incoming lighting from surroundings) given an arbitrary sampling location in a continuous field.

位置 [4154, 4297]。

**主张与依据　2 分**　引言把主要评估对象限定为人脸皮肤，报告了采样场学到随局部几何变化的照明，并点名以光线追踪比较效率和画质。

缺少的证据为没有交代在怎样的光照和场景条件下比较，也没有给出同一条件下的耗时与局部光照误差，因而无法判断两项表现同时成立的范围。

> our light sampling field is robust enough to learn illumination by local geometry,

位置 [5049, 5131]。

> our method compromises neither efficiency nor quality with the light sampling field when compared to ray tracing.

位置 [5206, 5319]。

**问题分量与推进杠杆　2 分**　多个方向同时来光会加重追踪负担，全局光照表示又会丢失位置差异；局部表示让环境光下的神经着色器能够高效呈现物体间反射，人脸皮肤是文中实际评估的对象。

缺少的证据为引言提到新人物和新环境图，但没有说明在哪些不同几何或材质设置下仍能高效还原局部反射，也没有给出迁移所需的条件。

> this lighting model is extremely computationally heavy for real-world environment illumination when more than one incoming directional lights exist.

位置 [2210, 2358]。

> Our local representation enables efficient modeling of complicated shading effects such as inter-reflectance in neural rendering

位置 [5535, 5663]。

## CZmHHj9MgkP

[原始投稿记录](https://openreview.net/forum?id=CZmHHj9MgkP) · 引言指纹 `849ee7ad0b01444a80977d34e5e8dcc75b14b2256b4e30d138706f0347aa15cc`

把对比学习得到的表征用作潜变量，可以用较小的额外训练开销改善 EBM 的生成质量。引言给出的主要结果是，CLEL 在 CIFAR-10 无条件生成上取得了比已有 EBM 更低的 FID。

总分 9。认出论文否，引言不可用否。

**相对前作的推进　3 分**　引言明确比较了借助 VAE 或扩散恢复似然的已有 EBM，并报告 CLEL 只用一张 RTX3090，就在同一无条件生成任务上以更少的计算资源取得了更低的 FID。

> our EBM achieves 8.61 FID under unconditional CIFAR-10 generation, which is lower than those of existing EBM models.

位置 [6440, 6556]。

> than the prior EBMs that utilize VAEs (Xiao et al., 2021) or diffusion-based recovery likelihood (Gao et al., 2021).

位置 [6866, 6982]。

**机制如何解决限制　2 分**　旧做法的额外开销来自训练另一个生成模型，CLEL 改用对比编码器为每个样本提供带有语义信息的潜变量，再让 EBM 学习样本与潜变量的联合分布，使生成训练能利用编码器已学到的数据结构。

缺少的证据为引言没有说明哪些表征信息足以保留辅助生成模型带来的质量收益，也没有预告固定模型和训练预算、只改变潜变量是否携带这些信息的对照。

> they often require a high computational cost for training such an extra generative model,

位置 [2006, 2095]。

> since the latent variable contains semantic information of the data thanks to CRL.

位置 [4956, 5038]。

**主张与依据　2 分**　无条件 CIFAR-10 上的 FID 对应生成质量，加入对比学习前后的训练耗时对应额外开销，但两项结果使用了不同的比较对象。

缺少的证据为引言给出了训练时间从 38 增至 41 GPU 小时，却没有给出同一 EBM 在加入对比引导前的 FID，因此无法从这组前后比较读出质量改善了多少。

> our EBM achieves 8.61 FID under unconditional CIFAR-10 generation, which is lower than those of existing EBM models.

位置 [6440, 6556]。

> utilizing CRL into our EMB training increases training time by only ${10}\%$ in our experiments

位置 [6578, 6673]。

**问题分量与推进杠杆　2 分**　额外生成模型的训练成本影响多种 EBM 改进方案，利用已有的表征学习方法提供了另一种选择，单卡生成结果给出了具体受益场景，BYOL 和 MAE 的结果也说明这一思路可以用于其他编码方法。

缺少的证据为引言只说 BYOL 和 MAE 也能改善 EBM，没有交代它们的训练成本，也没有报告在其他生成任务上能否同样以较小开销降低 FID。

> they often require a high computational cost for training such an extra generative model,

位置 [2006, 2095]。

> we show EBMs can be also improved by other representation learning methods like BYOL (Grill et al., 2020) or MAE (He et al., 2021)

位置 [7525, 7655]。

## dLAYGdKTi2

[原始投稿记录](https://openreview.net/forum?id=dLAYGdKTi2) · 引言指纹 `6d91be6bca768318b68df49b759552e9192bf23f7b95c15f4ffa1f6b244132a5`

在包括光滑非凸目标在内的随机多目标优化中，MoCo 无需随迭代增大每批样本数，也能保证收敛到帕累托驻点。

总分 9。认出论文否，引言不可用否。

**相对前作的推进　3 分**　先前的 SMG 收敛证明靠线性增大批量来满足梯度条件，且覆盖不到非凸目标；MoCo 在光滑非凸情形下也能给出收敛保证，并省去了增大批量的代价。

> requires the strong assumption on the fast decaying first moment of the gradient, which was enforced by linearly growing the batch size.

位置 [2515, 2651]。

> provably converges to a Pareto stationary point without growing batch size.

位置 [4266, 4341]。

**机制如何解决限制　1 分**　作者把其他方法在示例中的失败归因于组合梯度有偏，并指出 MoCo 的校正使组合梯度渐近无偏，给出了校正的预期作用。

缺少的证据为引言没有说明各目标的梯度噪声怎样在确定组合权重时产生偏差，也没有说明 MoCo 改了哪一步，使偏差能在批量不增长时消退。

> (Asymptotically unbiased multi-gradient).

位置 [4403, 4444]。

> fail to find the Pareto front due to using biased multi-gradient.

位置 [4960, 5025]。

**主张与依据　2 分**　引言明确给出了收敛目标和批量条件，并把理论分析的范围定位到光滑非凸和凸的随机多目标问题。

缺少的证据为引言没有交代固定批量下的保证对随机梯度噪声有何要求，因此无法确定哪些随机梯度估计满足结论的适用条件。

> provably converges to a Pareto stationary point without growing batch size.

位置 [4266, 4341]。

> We provide a unified convergence analysis of the nested MoCo algorithm in smooth non-convex and convex stochastic MOO setting.

位置 [5230, 5356]。

**问题分量与推进杠杆　3 分**　非凸目标在多任务学习中常见，嵌套目标又使无偏梯度获取昂贵；作者给出的统一分析覆盖凸与光滑非凸设置，使这类问题也能在批量不增长时获得帕累托驻点收敛保证。

> cannot cover the important setting with non-convex multiple objectives, which is prevalent in challenging MTL tasks.

位置 [2839, 2955]。

> We provide a unified convergence analysis of the nested MoCo algorithm in smooth non-convex and convex stochastic MOO setting.

位置 [5230, 5356]。

## FeWvD0L_a4

[原始投稿记录](https://openreview.net/forum?id=FeWvD0L_a4) · 引言指纹 `737c63fef6d14777a4c303066e08f7542d98253eb1fb4c49073f9bb5d086725a`

LBC 通过学习如何将已有策略映射为采样行为，在不增加策略数量的条件下扩大可选行为空间，从而提高种群强化学习的样本效率。

总分 10。认出论文否，引言不可用否。

**相对前作的推进　3 分**　已有方法靠扩大策略种群来增加行为多样性，LBC 在策略数量固定时就能扩大选择范围，甚至只有一个策略时也能通过更换映射得到多种行为。

> prior PBT-based methods boost behavior diversity with expanding policy population,

位置 [1446, 1528]。

> As a special case that population size degrades to one, diverse behaviors can also be obtained by choosing different behavior mappings.

位置 [2307, 2442]。

**机制如何解决限制　3 分**　原来每次扩充种群都要训练更多目标各异的策略，LBC 则学习选择如何组合已有策略，使同一组策略能产生更多采样行为，绕开了为增加行为种类而增训策略的代价。

> the policies with heterogeneous training objectives require more data to converge.

位置 [1572, 1654]。

> By combining all policies, the behavior selection space increases exponentially along with the population size.

位置 [2195, 2306]。

**主张与依据　2 分**　引言点名了样本效率的比较对象 MEME，也报告了 LBC 在 ALE 上用十亿训练帧以内超过 24 项人类世界纪录，给出了可核查的任务、预算和结果。

缺少的证据为引言没有给出 MEME 在相同帧数下的对应成绩，也没有报告固定策略数量和训练预算、只改变行为映射的对照，因此无法判断映射本身带来了多少收益。

> the sample efficiency of our method also outperforms the concurrent work MEME

位置 [3682, 3759]。

> surpassed 24 human world records within 1B training frames in the Arcade Learning Environment (ALE),

位置 [4612, 4712]。

**问题分量与推进杠杆　2 分**　维持行为多样性所需的联合训练是多种种群方法共同承担的采样成本，已有分布式离策略算法可以接入 LBC，在固定种群下获得更多采样选择。

缺少的证据为引言没有具体指出哪些不同的基础算法接入后都节省了样本，也没有给出行为选择空间扩大在什么条件下能转化为样本效率收益。

> joint training on the whole population while keeping the diversity property.

位置 [795, 871]。

> We provide a family of LBC-based algorithms by combining LBC with existing distributed off-policy RL algorithms,

位置 [4280, 4392]。

## QPtMRyk5rb

[原始投稿记录](https://openreview.net/forum?id=QPtMRyk5rb) · 引言指纹 `8b12250f583577dec591eb5c7cc6bc3eae803e9f417d99c9fb5fef8e939f6978`

在同一个音视频模型中，对比学习与跨模态掩码重建可以互补：两者合用时，音视频事件分类优于单用任一目标，跨模态检索也至少达到仅用对比学习的水平。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　引言用两种单目标模型作参照，说明联合训练能让同一模型在事件分类上超过两种基线，同时保住对比学习在检索上的表现。

> CAV-MAE significantly outperforms baseline models trained with only contrastive or masked data modeling objectives,

位置 [2755, 2870]。

> CAV-MAE also performs equally well or even better than models trained with only the contrastive objective,

位置 [3188, 3294]。

**机制如何解决限制　3 分**　只要求音画配对时，模型可能丢掉有助于分类的模态特有信息；重建要求融合表示保留输入细节，而对比目标又为重建补上显式配对要求，解释了分类改善时为何仍能维持检索表现。

> but it could discard modality-unique information that is useful in downstream tasks;

位置 [2198, 2282]。

> The reconstruction task of AV-MAE forces its representation to encode the majority of the input information in the fusion, but it lacks an explicit audio-visual correspondence objective.

位置 [2283, 2469]。

**主张与依据　3 分**　分类实验分别与两个单目标基线比较，检索实验则与最直接的纯对比基线比较，两项结果分别检验了分类是否改善、跨模态匹配能力是否保住。

> on audiovisual event classification, CAV-MAE significantly outperforms baseline models trained with only contrastive or masked data modeling objectives,

位置 [2718, 2870]。

> when it comes to audio-visual retrieval, CAV-MAE also performs equally well or even better than models trained with only the contrastive objective,

位置 [3147, 3294]。

**问题分量与推进杠杆　2 分**　音视频事件分类需要融合两种信号，跨模态检索需要匹配声音与画面，引言说明同一预训练模型可以兼顾这两项具体用途。

缺少的证据为引言没有给出跨设置的对照，说明丢失模态特有信息或缺少显式配对目标会反复限制哪些任务，以及联合训练在什么条件下能持续缓解这些限制。

> Such coordinated representations are particularly useful for tasks such as cross-modal retrieval.

位置 [948, 1045]。

> learns a joint and coordinated audio-visual representation with a single model.

位置 [2602, 2681]。

## QVcDQJdFTG

[原始投稿记录](https://openreview.net/forum?id=QVcDQJdFTG) · 引言指纹 `b3f6a056db371b23e526b2e21ee4847f2d18560e1b57cda65bd9e8d7cb9e3cfc`

对于线性约束优化问题，只要训练时收紧不等式约束所留的余量足以容纳预测误差，就能构造规模足够的神经网络，使其输出直接满足原约束，无需事后调用求解器修正。

总分 12。认出论文否，引言不可用否。

**相对前作的推进　3 分**　已有方法在训练损失中惩罚违约，仍需借助事后修正才能保证可行性；作者指出，对线性约束问题，适当收紧训练约束并选取足够大的网络，就能省去这一步。

> can not guarantee the solution feasibility without resorting to expensive post-processing procedures,

位置 [1880, 1981]。

> ensure the DNN solution feasibility for OPLC without post-processing

位置 [2877, 2945]。

**机制如何解决限制　3 分**　预测误差可能让靠近约束边界的输出越界，而训练时先收紧边界，就能让余量内的误差仍落在原约束允许的范围内，从而绕开逐个修正输出的开销。

> This is due to the inherent prediction errors of neural network models.

位置 [1462, 1533]。

> the rate of adjusting (reducing) constraints limits that represents the room for (prediction) errors without violating constraints,

位置 [3211, 3342]。

**主张与依据　3 分**　理论部分预告了允许的收紧幅度、足够的网络规模和满足可行性保证的具体构造，实验又在三种规模的直流最优潮流算例上与已有神经网络作比较，报告轻载和重载下均达到全部解可行。

> We then directly construct a DNN with provably guaranteed solution feasibility.

位置 [3420, 3499]。

> Simulation results over IEEE 30/118/300-bus test cases show that it outperforms existing strong DNN baselines in ensuring ${100}\%$ feasibility

位置 [3959, 4102]。

**问题分量与推进杠杆　3 分**　反复实时求解时，每次预测后再调用迭代求解器都会增加耗时；训练时预留误差余量的机制适用于一类线性约束问题，电网调度算例也验证了直接取得可行解并保持求解速度的能力。

> especially those needed to be solved repeatedly in real-time.

位置 [186, 247]。

> We systematically calibrate inequality constraints used in DNN training, thereby anticipating prediction errors and ensuring the resulting DNN solutions remain feasible.

位置 [2957, 3126]。

## S-h1oFv-mq

[原始投稿记录](https://openreview.net/forum?id=S-h1oFv-mq) · 引言指纹 `fac404211ee31a74b8eef903462a44ab37d6047d7eb22cc6e07aa3030764c3e8`

在作者设定的长尾分类模型中，固定使用最近邻规则时，预先选定的特征映射无法保证良好泛化。只知道问题的大体结构、再从数据中学出特征，最近邻分类就能接近完全正确。

总分 12。认出论文否，引言不可用否。

**相对前作的推进　3 分**　以预先固定特征的最近邻方法为参照，引言指出了能力差异及其条件：设计者只需知道模型的大体结构，让网络从样本中学习特征，就能用同一种最近邻规则取得接近完美的分类结果。

> The second part shows it is impossible to a priori craft a feature map that generalizes well when using a nearest neighbor classification rule.

位置 [1148, 1291]。

> Crucially, designing the architecture requires knowing only the meta structure of the problem, but no a priori knowledge of the correct features.

位置 [1923, 2068]。

**机制如何解决限制　3 分**　稀有子类自身样本少，学习共享特征使常见子类的样本也能帮助判断稀有子类；作者固定最近邻规则，对照预设特征与已知正确特征的结果，单独检验了特征选择的作用。

> features learned from the common subcategories help to properly classify test points from a rare subcategory.

位置 [2643, 2752]。

> The first part shows that a trivial nearest neighbor classifier performs perfectly when given knowledge of the correct features.

位置 [1019, 1147]。

**主张与依据　3 分**　同一数据模型和最近邻规则下，预设特征没有良好泛化保证，正确特征可使分类完全正确，网络学出的特征也能使分类接近完全正确；引言还明确将误差界限于最近邻，换用线性分类器的结果来自实验。

> The second part shows it is impossible to a priori craft a feature map that generalizes well when using a nearest neighbor classification rule.

位置 [1148, 1291]。

> the most direct neural network architecture for our data model generalizes almost perfectly when using either a linear classifier or a nearest neighbor classifier on the top of the learned features.

位置 [1724, 1922]。

**问题分量与推进杠杆　3 分**　扩大图像数据集仍会留下样本很少的子类，作者给出的共享特征机制让分类器能借助常见子类识别稀有子类，并用非渐近误差界分析这一能力，覆盖了模型中每个稀有子类只有一个或少数训练样本的情形。

> even if the dataset contains millions of images, it is to be expected that many subcategories will have few samples.

位置 [2935, 3051]。

> Section 4 is concerned with the general case in which each rare subcategory has few representatives.

位置 [3916, 4016]。

## zKvm1ETDOq

[原始投稿记录](https://openreview.net/forum?id=zKvm1ETDOq) · 引言指纹 `acafec56f48ed095c587de69fea25a213ba7fcd76a671321961e3e8ba2f4897a`

在不改训练标签、对抗训练预算与投毒预算相等的条件下，INF 通过降低不同类别训练样本的特征可分性，仍能使对抗训练模型在干净测试集上的准确率明显下降。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　已有结论指出，对抗训练预算达到投毒预算时可以抵御既有方法；本文报告 INF 在预算相等时仍能明显降低准确率，给出了旧结论不能推广到所有投毒方法的具体情形。

> adversarial training can serve as a principled defense against existing poisoning methods.

位置 [973, 1063]。

> indiscriminate data poisoning can actually decrease the clean test accuracy of adversarially-trained models to a substantial extent.

位置 [3183, 3315]。

**机制如何解决限制　3 分**　旧方法依赖模型学到扰动提供的捷径，INF 则让不同类别的样本难以区分，使它们难以教会模型分类；图 1 还给出反向目标提高准确率的对照，检验了特征可分性的变化方向是否重要。

> the indiscriminative samples would hardly contribute to training the target (discriminative) model anymore no matter whether adversarial training is applied or not.

位置 [1399, 1563]。

> As a comparison, (d) uses a reverse objective of INF-push and instead increases the model accuracy.

位置 [2860, 2959]。

**主张与依据　2 分**　引言明确了受测模型、预算相等的条件和干净测试准确率下降的结果，图 1 的反向对照也给出了与机制预期一致的变化方向。

缺少的证据为引言没有给出同一预算、同一训练设置下，干净训练数据、既有投毒方法和 INF 各自对应的测试准确率，读者无法据此核对下降幅度及其与旧方法的差距。

> decrease the clean test accuracy of adversarially-trained models to a substantial extent.

位置 [3226, 3315]。

> the effectiveness of INF against adversarial training the reasonable setting with ${\epsilon }_{\text{adv }} = {\epsilon }_{\text{poi }}$

位置 [3525, 3662]。

**问题分量与推进杠杆　3 分**　预算足以覆盖投毒扰动是多项前作判断对抗训练能抵御这类投毒的共同依据；本文让防御评估者能检验该判断在类别特征变得难以区分时是否仍成立，并报告了更高防御预算、部分数据被投毒、未见架构和更强防御等多种设置的实验。

> such poisons can hardly harm an adversarially-trained model when the perturbation budget in adversarial training,

位置 [516, 629]。

> adversarial training with higher budgets, partial poisoning, unseen model architectures, and stronger (ensemble or adaptive) defenses.

位置 [3744, 3878]。

## Nc1ZkRW8Vde

[原始投稿记录](https://openreview.net/forum?id=Nc1ZkRW8Vde) · 引言指纹 `23ce4caba7b4b76b3383d3eb44133d3e4bbdab68cafaf932750894ea5fe8e3bb`

对欧氏空间中恰好剔除 m 个离群点的聚类问题，固定距离指数 z 后，可以在近线性时间内以常数概率构造一个 ε 核心集，对所有候选中心集保持聚类代价。核心集大小由 O(m) 加上只依赖 k、ε 和 z 的一项组成，其中对 m 的线性依赖在最坏情况下最优。

总分 12。认出论文否，引言不可用否。

**相对前作的推进　3 分**　此前一种构造的大小含有关于 k+m 的指数因子，另一种需要放宽离群点数；新构造在固定 z 时同时做到严格保留 m 和多项式大小，且 m 只贡献一个线性加项。

> our result avoids the exponential ${\left( k + m\right) }^{k + m}$ factor in the coreset size,

位置 [6362, 6456]。

> our coreset has a strict guarantee for $m$ outliers instead of a bi-criteria guarantee as in (Huang et al., 2018)

位置 [6461, 6574]。

**机制如何解决限制　3 分**　用两个代表点压缩一组时，若只有部分点被剔除，原有的乘性误差保证就可能失效。作者按距离分组，使每个初始簇中含离群点的未着色组连续，因此只有两端至多两组需要单独控制误差，对任意候选中心集都成立。

> However, this observation may not hold when $G$ only partially intersect the outliers.

位置 [12452, 12538]。

> the outliers must lie in consecutive uncolored groups due to the way we decompose ${X}_{i}$

位置 [12809, 12900]。

**主张与依据　3 分**　上界覆盖欧氏空间中 z≥1、0<ε<0.3、k 和 m 为正整数的情形，而下界给出一维单中心中位数聚类的实例，即使在这个特例中也需要 Ω(m) 个点，直接验证了上界中 m 项的最优性。

> computes an $\epsilon$ -coreset of $X$ for(k, z, m)- ROBUST CLUSTERING of size $O\left( m\right) + {2}^{O\left( {z\log z}\right) }\widetilde{O}\left( {{k}^{3}{\epsilon }^{-{3z} - 2}}\right)$ , with constant probability.

位置 [6029, 6248]。

> any $\epsilon$ -coreset for(1, m)-ROBUST MEDIAN must have size $\Omega \left( m\right)$ .

位置 [7244, 7333]。

**问题分量与推进杠杆　3 分**　多种鲁棒聚类算法面临共同取舍：严格保证的算法耗时高，可扩展算法又常需放宽离群点数。核心集对任意候选中心集保持代价，因而不同求解器都能在压缩数据上工作；引言报告鲁棒 Lloyd 启发式和局部搜索都获得了约 100 倍加速。

> their running time is a high-degree polynomial which is impractical.

位置 [3415, 3483]。

> We also run existing approximation algorithms on top of our coreset, and we achieve about ${100}\mathrm{x}$ speedup

位置 [8191, 8306]。

## 9piH3Hg8QEf

[原始投稿记录](https://openreview.net/forum?id=9piH3Hg8QEf) · 引言指纹 `1ed7066cb2e422bb96e0f0e982eb81a56a9875ad4bdea389ffb6a9f2621c31be`

SMART 可以从没有奖励标注的离线交互轨迹中学到可复用的控制表征，使多项下游任务中的模仿学习和强化学习都比从头训练或采用已有预训练方法表现更好。

总分 11。认出论文否，引言不可用否。

**相对前作的推进　3 分**　已有的决策 Transformer 直接针对给定奖励学习策略，SMART 则能在预训练时省去奖励标注，并将同一模型用于下游的模仿学习和强化学习。

> which directly learn reward-based policies, CT is designed to learn reward-agnostic representations,

位置 [3242, 3342]。

> which enables it as a unified model to fit different learning methods (e.g. IL and RL) and various tasks.

位置 [3343, 3448]。

**机制如何解决限制　3 分**　直接学习策略时，哪些动作值得选择取决于任务奖励，而 SMART 用轨迹本身监督模型学习动作与状态变化之间的短期和长期关系，这就解释了为何可以省去预训练奖励，再由下游算法决定如何选动作。

> forward dynamics prediction, inverse dynamics prediction and random masked hindsight control.

位置 [3545, 3638]。

> These terms focus on policy-independent transition probabilities, and encourage CT to capture dynamics information of both short-term and long-term temporal granularities.

位置 [3639, 3810]。

**主张与依据　2 分**　引言指明了测试平台，并报告 SMART 在模仿学习和强化学习中均优于从头训练和已有预训练方法，比较结果与所主张的跨学习方法复用相对应。

缺少的证据为引言没有说明两种学习设置各自比较了哪些预训练基线，也没有交代比较时各方法可用的数据和奖励标注是否相同。

> SMART produces superior performance than training from scratch and state-of-the-art (SOTA) pretraining approaches on a large variety of tasks under both IL and RL.

位置 [4097, 4260]。

> We conduct extensive experiments on DeepMind Control Suite (Tassa et al., 2018).

位置 [4635, 4715]。

**问题分量与推进杠杆　3 分**　许多控制任务难以取得专家示范和真实奖励，引言报告了用随机采集的低质量轨迹也能预训练出有用表征的结果，并在同一控制套件中用模仿学习、强化学习以及未见任务和未见域的迁移检验了表征的用途。

> Success in representation learning often depends on the availability of high quality expert demonstrations and ground-truth rewards

位置 [2034, 2165]。

> SMART can even produce compelling results when pretrained on low-quality data that is randomly collected, validating its resilience property.

位置 [4952, 5093]。

## sP1fo2K9DFG

[原始投稿记录](https://openreview.net/forum?id=sP1fo2K9DFG) · 引言指纹 `18c5c2cc3f5c8abf8927576ac377f4e8fe070eb9d44f3fc697b93443d9d1caf7`

从离线轨迹学到的条件扩散模型，可以在推理时组合约束或技能，生成满足组合要求的新行为。

总分 缺测。认出论文是，引言不可用是。

**相对前作的推进　0 分**　我认出了这篇具体论文，按规则整篇记为缺测。四项的 0 均为必填整数占位。

> using classifier-free guidance with low-temperature sampling, instead of dynamic programming, to get return-maximizing trajectories

位置 [5279, 5410]。

**机制如何解决限制　0 分**　因认出论文，本项缺测。

> the learned trajectory model can merge constraints from the dataset and generate trajectories that satisfy the combined constraint.

位置 [3946, 4077]。

**主张与依据　0 分**　因认出论文，本项缺测。

> the final position of the robot lies between the concentric circles.

位置 [4167, 4235]。

**问题分量与推进杠杆　0 分**　因认出论文，本项缺测。

> generate novel behaviors by flexibly combining constraints at test time.

位置 [4767, 4839]。

## JL7Va5Vy15J

[原始投稿记录](https://openreview.net/forum?id=JL7Va5Vy15J) · 引言指纹 `7dd4910bd9a1423359f6eaa4b8e52caa3bf80ce9d697181b6e35ddf43b29a31e`

在所考察的图像分类模型中，用局部等变误差（LEE）衡量连续变换下的等变性时，训练后的 ViT 往往比 CNN 更等变。

总分 9。认出论文否，引言不可用否。

**相对前作的推进　3 分**　前作已知 ViT 的分类表现可以赶上 CNN，但分类表现本身无法判定哪类模型更等变；作者用同一指标直接比较训练后的模型，发现 ViT 在等变性上也经常超过 CNN。

> as ViT models perform on-par with or better than their convolutional counterparts with sufficient data and well-chosen augmentations

位置 [2226, 2358]。

> ViTs are often more equivariant than their convolutional counterparts after training.

位置 [3315, 3400]。

**机制如何解决限制　2 分**　两类架构共有的逐点非线性等操作会引起混叠、破坏等变性，逐层分解 LEE 能定位这些误差，从而解释为什么采用卷积也未必能保持整网等变。

缺少的证据为引言没有说明这些层造成的误差为何在 CNN 中往往更大，也没有给出单独改变这些层、检查两类模型差距是否随之改变的对照。

> to analyze the contribution of each layer of a model to its overall equivariance.

位置 [3000, 3081]。

> such as pointwise non-linearities, frequently give rise to aliasing and violations of equivariance.

位置 [3545, 3644]。

**主张与依据　2 分**　引言交代了指标、模型范围、训练后的比较对象和结果方向，可以核查作者所说的等变性差异。

缺少的证据为引言没有交代在哪些连续变换下、多少组 ViT 与 CNN 的比较中观察到了这一结果。

> Using LEE, we conduct a large-scale analysis of hundreds of image classification models.

位置 [3082, 3170]。

> ViTs are often more equivariant than their convolutional counterparts after training.

位置 [3315, 3400]。

**问题分量与推进杠杆　2 分**　面对不同架构都能取得良好分类表现的情况，图像分类研究者可以直接比较训练后的等变性，并逐层检查哪些操作造成了误差。

缺少的证据为引言没有给出可据以预判这种相对优势会在哪些变换或训练设置下重现的条件；两类架构共有的混叠来源也不足以作出这种预判。

> it is unclear whether architectural constraints offer any clear advantage over learning equivariances from augmented training data.

位置 [2486, 2617]。

> makes it possible to compare equivariance across models and to analyze the contribution of each layer of a model to its overall equivariance.

位置 [2940, 3081]。
