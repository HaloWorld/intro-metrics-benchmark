# 第二次五档量表体检

**尚未过关，继续暂缓正式冻结。** 30 篇新的 ICLR 2023 匿名投稿中，28 篇可计分，2 篇被读者认出。总分用了 5 个取值，78/378 对论文同分（20.6%）。独立复核支持 60/61 个 3–4 分。

评分前的本地提交是 `1a35c0a`。从 1,065 篇合格候选中，在 Poster、前 25% 展示档、前 5% 展示档各按固定顺序选 10 篇，锁定后全部尝试。第一批 24 篇及 6 篇候补、历史审稿归纳与案例用稿均已排除。三档等量抽取便于检查高低分的证据，表中比例只用于描述这一批。评分模型只读匿名引言。

## 四项的分布

| 项目 | 0 分 | 1 分 | 2 分 | 3 分 | 4 分 | 4 分占比 | 占用档数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| ① 相对前作的推进 | 0 | 0 | 5 | 23 | 0 | 0.0% | 2 |
| ② 机制为何解决限制 | 0 | 0 | 17 | 11 | 0 | 0.0% | 2 |
| ③ 主张与依据 | 0 | 1 | 9 | 16 | 2 | 7.1% | 4 |
| ④ 问题分量与推进杠杆 | 0 | 0 | 19 | 9 | 0 | 0.0% | 2 |

这批的 112 个有效分项里，109 个落在 2 或 3 分（97.3%）。上批为 79/80。2 和 3 在新旧量表中的含义不同，两组计数用来查看打分是否仍然拥挤。

①、②、④各自只用到了 2 和 3 两档。①有 23/28 篇得到 3 分。顶格比例受到控制，能否拉开普通合格稿和有实质突破的稿件，仍要看中间几档的实际使用。

## 总分和平局

| 总分 | 8 | 9 | 10 | 11 | 12 |
|---|---:|---:|---:|---:|---:|
| 篇数 | 2 | 9 | 5 | 5 | 7 |

从 0–16 的原始和分计算，同分对数为 78，全部不同论文对数为 378。中位数为 10.0，样本标准差为 1.34。
有效稿有 13 种四项分数组合。平局中，33 对连四个分项都相同，另 45 对是强项和弱项相抵、相加后同分。
首轮为 52/190（27.4%），用了 5 个取值。这是两批不同论文，不能把变化全部归因于换量表。两次体检都没有计算论文分档排对率。

## 格式、逐字回指与高分证据

30/30 篇按顺序填全了保留意见、证据、理由和等级。120/120 条保留意见按中文句末标点计为一句。共 380/380 个引文片段能在模型实际读到的引言中逐字、唯一定位，30/30 篇的所有引文都能定位。每篇缺测原因见逐篇表，一篇可有多种原因。

有效稿的 112 个分项全部另做引文复核，110 项得到支持。每次只给同一维度下不同论文各自的原始选句和档位，隐藏引言其余部分、评分理由、主张、保留意见和出处。复核沿用同一型号，使用新的隔离会话。表中分子是仅凭该项引文即可支持的项数。

| 项目 | 2 分支持 / 该档 | 3 分支持 / 该档 | 4 分支持 / 该档 |
|---|---:|---:|---:|
| ① 相对前作的推进 | 5/5 | 23/23 | 本档无人 |
| ② 机制为何解决限制 | 17/17 | 11/11 | 本档无人 |
| ③ 主张与依据 | 8/9 | 15/16 | 2/2 |
| ④ 问题分量与推进杠杆 | 19/19 | 9/9 | 本档无人 |

<details><summary>展开 1 项高分引文的具体缺口</summary>

| 序号 | 原评分 | 只看该项选句时的保留 |
|---:|---|---|
| 19 | ③ 主张与依据 · 3 分 | 七个数据集、两种设置下的基线比较支持平均性能提升，同层数对照也支持推理加速。对于捕捉图结构和抗噪的主张，引文没有给出能区分结构学习收益与一般精度提升的对照，也没有说明抗噪效果在哪些噪声条件下成立。 |

</details>

## 逐条验收

| 检查 | 结果 |
|---|---|
| 至少 20 篇有效 | 达到 |
| 各项顶格至多 30% | 达到 |
| 每项和总分各占至少三个档 | 未达到 |
| 总分平局低于 15% | 未达到 |
| 总分平局低于 18% | 未达到 |
| 所有答卷格式通过 | 达到 |
| 所有原始引文逐字唯一回指 | 达到 |
| 所有 3–4 分的原始选句独立支撑所报档位 | 未达到 |
| 固定案例能展示 2、3、4 分 | 达到 |
| 全部展示案例的选句支持所报档位 | 未达到 |

宽口径采用低于 18%，另报低于 15% 的严格线。语义复核有分歧时，保留第一次评分原样计入分布和平局，不降分重算、不补句、不调权。

## 按登记顺序抽出的四篇

先按 2、3、4 分各取一篇，优先选④。再补一篇尚未入选的高分证据缺口。如仍有空位，按原顺序补齐。下方逐字列出读者该项的全组选句，保留其原始保留意见和独立核查结论。

### 第 01 篇 · ④ 问题分量与推进杠杆 · 原评 2 分

在解释多变量时间序列模型时，WinIT 考虑同一特征后续观测之间的依赖，并汇总某次观测对窗口内多个预测的影响，从而能识别延迟起作用的观测，改善特征重要性解释。

**读者先写的保留**　引言交代了时间序列解释者能从中获得什么，但金融和医疗只是应用背景，文中没有给出这些场景中因识别出延迟影响而成为可能的下游工作。

> Explanations provide transparency and aid reliable decision making, especially in domains such as finance and healthcare, where explainability is often an ethical and legal requirement (Amann et al., 2020; Prenio & Yong, 2021). Multivariate time series data is ubiquitous in these sensitive domains, however explaining time series models has been relatively under explored.

> Furthermore, it is important to note that the same observation of a feature can vary in importance to predictions at different times, which we refer to as the temporal dependency in feature importance. For example, there can be a delay between important feature shifts and a change in the model's predictions. These temporal dynamics can be difficult for current explainability methods to capture.

> To capture the varying importance of the same feature observation to predictions at different times, WinIT aggregates the importance to predictions over a window of time steps to generate its final score. This allows our approach to identify important features that have delayed impact on the predictive distribution, thus better capturing temporal dynamics in feature importance.

> - We conduct extensive experiments and demonstrate that our approach leads to a significant improvement in explanation performance on real-world data, and is more stable under different evaluation settings.

**给分理由**　需要解释时间序列预测的人面临一个具体困难：预测改变时，起作用的特征可能早已发生变化。WinIT 给出的直接收益是能把这种较早的观测标为重要。引文报告的结果止于解释表现，金融和医疗场景中使用这些解释后取得了什么结果仍未交代。四项合计 9/16。

**独立复核 · 支持**　解释多变量时间序列预测时，现有方法难以识别对后续预测才产生影响的特征。WinIT 汇总多个时间步上的重要性，能识别这类延迟影响，引文也报告了真实数据上解释效果的改善。

[本篇投稿来源](https://openreview.net/forum?id=C0q9oBc3n4)

### 第 03 篇 · ④ 问题分量与推进杠杆 · 原评 3 分

把当前最可能的类别与已有图像特征一起用于调整卷积的采样位置和核权重，可以让骨干网络提取更有助于区分候选类别的特征，并改善视觉识别表现。

**读者先写的保留**　图像分类和实例分割都有可核查的收益，但引言未指出旧约束曾使哪一类下游工作无法开展。

> Beginning with the AlexNet (Krizhevsky et al., 2012) and its revolutionary performance on the ImageNet image classification challenge, convolutional neural networks (CNNs) have achieved significant success for visual recognition tasks, such as image classification (Deng et al., 2009), instance segmentation (Zhou et al., 2017) and object detection (Lin et al., 2014). Lots of powerful CNN backbones are proposed to improve the performances, including greater scale (Simonyan & Zisserman, 2014; Szegedy et al., 2015; He et al., 2016), more extensive connections (Huang et al., 2017; Xie et al., 2017; Sun et al., 2019; Yang et al., 2018), and more sophisticated forms of convolution (Dai et al., 2017; Zhu et al., 2019; Yang et al., 2019). Most of these architectures follow the representation-to-classification paradigm, where representations of the input are firstly generated by category-agnostic convolutional operations, and then fed into classifiers for specific perceptual tasks. Consequently, all inputs are processed by consecutive static convolutional operations and expressed as universal representations.

> Given preceding instance features and top- $k$ likely classes, sampling offsets and weight offsets are generated via non-linear layers. These offsets are added to regular grid sampling locations and static kernel weights of a standard convolution, respectively.

> The proposed contextual convolution can be used as a drop-in replacement for existing convolutions in CNNs and trained end-to-end without additional supervision. Serving as a general-purposed backbone, the newly proposed Contextual CNN is compatible with other backbones or methods in a broad range of vision tasks, including image classification, video classification and instance segmentation. Its performance surpasses the counterpart models by a margin of +1.8% top-1 accuracy (with $3\%$ additional computational cost) on ImageNet-1K (Deng et al.,2009), +2.3% top-1 accuracy on Kinetics-400 (Kay et al., 2017), +1.1% box AP and +1.0% mask AP on COCO (Lin et al., 2014), demonstrating the potential of contextualized representation learning for vision tasks.

**给分理由**　图像分类和实例分割都使用这类骨干，静态卷积使它们在采样、提取特征时无法针对候选类别作调整。替换卷积后，收益同时体现在 ImageNet-1K 的分类准确率和 COCO 的框、掩码 AP 上，覆盖了不同的下游任务。四项合计 10/16 分。

**独立复核 · 支持**　图像分类、视频分类和实例分割中的常见卷积骨干共享一个限制：静态卷积的采样位置和权重无法随实例及其可能类别调整。换用上下文卷积后，图像和视频分类的 top-1 准确率分别提高了 1.8 和 2.3 个百分点，实例分割的掩码 AP 提高了 1.0，给出了跨任务的实际收益。

[本篇投稿来源](https://openreview.net/forum?id=PldynS56bN)

### 第 11 篇 · ③ 主张与依据 · 原评 4 分

在齐次随机块模型中，两类社群划分能否通过假设检验区分，既取决于社群内外连边概率的差异，也取决于两类划分的组合距离。引言用这两个距离的乘积分别给出检验有效的充分条件和任何检验都无法可靠区分的极小极大区域。

**读者先写的保留**　极小极大下界回答了最强的替代解释，即换一种检验能否在所述低信号区成功；它与充分条件之间仍有空档，因此证据只支持引言分别划出的两个区域。

> We consider the SBM with $n$ nodes and $K$ communities. Denote the community assignment of the nodes by $z = \left( {z\left( 1\right) ,\ldots , z\left( n\right) }\right)  \in  \{ 1,\ldots , K{\} }^{n}$ . The homogeneous SBM assumes that the edges of the random graph are independent Bernoulli random variables with connection probability $p$ if $z\left( i\right)  = z\left( j\right)$ and $q$ if $z\left( i\right)  \neq  z\left( j\right)$ . Let ${\mathcal{C}}_{0},{\mathcal{C}}_{1} \subset  \{ 1,\ldots , K{\} }^{n}$ be two disjoint community assignment families. We are interested in the general community property test:
> $$ {\mathrm{H}}_{0} : z \in  {\mathcal{C}}_{0}\text{ versus }{\mathrm{H}}_{1} : z \in  {\mathcal{C}}_{1}\text{. } \tag{1.1} $$

> We characterize the hardness of the test by two kinds of "distances": the probabilistic distance between $p$ and $q$ , and the combinatorial distance between ${\mathcal{C}}_{0}$ and ${\mathcal{C}}_{1}$ . The existing literature on community detection only focused on the probability distance, e.g., the Rényi divergence $I\left( {p, q}\right)  =$ $- 2\log \left( {\sqrt{pq} + \sqrt{\left( {1 - p}\right) \left( {1 - q}\right) }}\right)$ (Zhang &Zhou,2016). In comparison, our paper introduce a novel combinatorial distance between ${\mathcal{C}}_{0}$ and ${\mathcal{C}}_{1}$ denoted as $d\left( {{\mathcal{C}}_{0},{\mathcal{C}}_{1}}\right)$ (see Definition 2.4) and propose a general testing method that is honest and powerful when
> $$ \text{Combinatorial-Probabilistic Trade-Off:}I\left( {p, q}\right) d\left( {{\mathcal{C}}_{0},{\mathcal{C}}_{1}}\right)  = \Omega \left( {n}^{\epsilon }\right)  \tag{1.2} $$
> for some arbitrarily small $\epsilon  > 0$ . On the other hand, we show the minimax lower bound of the test in the sense that ${\mathrm{H}}_{0}$ and ${\mathrm{H}}_{1}$ in (1.1) cannot be differentiated when $I\left( {p, q}\right) d\left( {{\mathcal{C}}_{0},{\mathcal{C}}_{1}}\right)  \leq  c\log n$ for some constant $c > {0.}^{1}$

**给分理由**　引文明确限定了独立伯努利边、社群内外两种连边概率和互不相交的划分族。对同一检验问题，乘积达到所述多项式量级时有方法可行，乘积至多为给定常数倍的对数时则有极小极大不可区分结论。后者给出了可靠区分的必要条件，排除了低信号区的困难仅由所提方法造成的解释。两条命题支撑的是两个区域，中间区域的精确分界仍未确定。

**独立复核 · 支持**　在边独立的齐次随机块模型中，对两个不相交的社群划分族，引文给出了由概率距离与组合距离的乘积决定的检验保证。对同一检验，乘积达到 Ω(n^ε) 时所提方法有效，乘积不超过 c log n 时极小极大下界表明两族不可区分；两界之间的区域仍未定。

[本篇投稿来源](https://openreview.net/forum?id=8qjSA5QACb40)

### 第 19 篇 · ③ 主张与依据 · 原评 3 分

在图节点预测中，将节点位置作为 MLP 的输入，并在蒸馏时学习节点间的相似性，可以提高预测表现，同时保持与既有图蒸馏方法相当的推理效率。

**读者先写的保留**　引言报告了预测表现与推理效率的比较，但只给出汇总表现，也没有报告拆分位置特征、相似性蒸馏和对抗增强各自作用的结果。

> Specifically, we first extract node position features from the graph and combine them with node content features as the input of MLPs. Thus MLPs can fully capture the graph structure as well as the node positional information. Then, we design a novel representational similarity distillation strategy to transfer the node similarity information from GNNs to MLPs, so that MLPs can encode the structural node affinity and learn more effectively from GNNs through hidden layer representations. After that, we introduce the adversarial feature augmentation to make MLPs noise-resistant and further improve the performance.

> We show that NOSMOG can capture graph structure and become robust to noises by incorporating the position features, representational similarity, and training with adversarial learning. To fully evaluate our model, we conduct extensive experiments on 7 public benchmark datasets in both transductive and inductive settings. Experiments show that NOSMOG can outperform the state-of-the-art method and also the teacher GNNs, with robustness to noises and fast inference speed. In particular, NOSMOG improves GNNs by 2.05%, MLPs by 25.22%, and existing state-of-the-art method by 6.63%, averaged across 7 datasets and 2 settings. In the meantime, NOSMOG achieves comparable efficiency to the state-of-the-art method and is ${833} \times$ faster than GNNs with the same number of layers.

**给分理由**　与同一既有最佳方法相比，完整模型在七个数据集、直推和归纳两种设置上的平均表现提高 6.63%，且推理效率相当。这一比较回应了增益是否靠更慢的推理换来的疑问。与 GNN 的速度比较还控制了层数。结果支持完整模型在所测范围内的平均收益，单凭这些结果仍无法把收益归因于某个结构学习环节。

**独立复核 · 引文不足**　七个数据集、两种设置下的基线比较支持平均性能提升，同层数对照也支持推理加速。对于捕捉图结构和抗噪的主张，引文没有给出能区分结构学习收益与一般精度提升的对照，也没有说明抗噪效果在哪些噪声条件下成立。

[本篇投稿来源](https://openreview.net/forum?id=Cs3r5KLdoj)

## 全部 30 篇

以下按预登记顺序排列。‘分项’依次为①②③④。缺测行保留读者填写的数字和引文偏移，这些数字不进入任何分数统计。

| 序号 | 论文 ID | 分项 | 有效总分 | 独立复核有保留的项 / 缺测原因 |
|---:|---|---|---:|---|
| 1 | C0q9oBc3n4 | 3 / 2 / 2 / 2 | 9 | 全部支持 |
| 2 | s4WVupnJjmX | 3 / 3 / 3 / 2 | 11 | 全部支持 |
| 3 | PldynS56bN | 3 / 2 / 2 / 3 | 10 | 全部支持 |
| 4 | C2ulri4duIs | 2 / 2 / 3 / 2 | 9 | 全部支持 |
| 5 | 6JMXLWX68Kj | 3 / 3 / 3 / 2 | 11 | 全部支持 |
| 6 | ja4Lpp5mqc2 | 3 / 2 / 1 / 2 | 8 | 全部支持 |
| 7 | nIMifqu2EO | 3 / 3 / 3 / 3 | 12 | 全部支持 |
| 8 | BYWWwSY2G5s | 3 / 2 / 2 / 2 | 9 | 全部支持 |
| 9 | bhfp5GlDtGe | 3 / 2 / 2 / 2 | 9 | 全部支持 |
| 10 | KB1sc5pNKFv | 3 / 3 / 3 / 3 | 12 | 全部支持 |
| 11 | 8qjSA5QACb40 | 3 / 2 / 4 / 3 | 12 | 全部支持 |
| 12 | k60XE_b0Ix6 | 3 / 3 / 3 / 3 | 12 | 全部支持 |
| 13 | SEh5SfEQtqB | 3 / 3 / 3 / 3 | 12 | 全部支持 |
| 14 | z9C5dGip90 | 2 / 2 / 2 / 2 | 8 | 全部支持 |
| 15 | TUBpc5rqGA | 2 / 2 / 3 / 2 | 9 | 全部支持 |
| 16 | 3OR2tbtnYC- | 3 / 2 / 3 / 3 | 11 | 全部支持 |
| 17 | f0a_dWEYg-Td | 3 / 2 / 3 / 2 | 10 | 全部支持 |
| 18 | vSVLM2j9eie | 0 / 0 / 0 / 0 | 缺测 | 认出论文、标记不可用 |
| 19 | Cs3r5KLdoj | 3 / 3 / 3 / 2 | 11 | ③ |
| 20 | ZTCxT2t2Ru | 3 / 3 / 3 / 3 | 12 | 全部支持 |
| 21 | hQ9V5QN27eS | 3 / 2 / 3 / 3 | 11 | 全部支持 |
| 22 | xSsW2Am-ukZ | 2 / 3 / 3 / 2 | 10 | 全部支持 |
| 23 | 1NAzMofMnWl | 3 / 2 / 2 / 2 | 9 | ③ |
| 24 | 0g0X4H8yN4I | 0 / 0 / 0 / 0 | 缺测 | 认出论文、标记不可用 |
| 25 | k4fevFqSQcX | 3 / 3 / 4 / 2 | 12 | 全部支持 |
| 26 | paGvsrl4Ntr | 3 / 2 / 2 / 2 | 9 | 全部支持 |
| 27 | 6H_uOfcwiVh | 2 / 2 / 3 / 2 | 9 | 全部支持 |
| 28 | GcM7qfl5zY | 3 / 2 / 2 / 2 | 9 | 全部支持 |
| 29 | Wc5bmZZU9cy | 3 / 2 / 3 / 2 | 10 | 全部支持 |
| 30 | Zeb5mTuqT5 | 3 / 3 / 2 / 2 | 10 | 全部支持 |

[完整细则](rubric.md) · [逐篇分数、全部引文、位置与复核理由](papers.jsonl.gz) · [精确计数](results.json) · [复现步骤](reproduce.md)
