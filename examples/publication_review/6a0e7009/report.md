# 作者改稿报告

稿件 6a0e7009973d6159266fffd6

## 引言四项改稿建议

### 引言排序分　10.5 / 16

四项原分等权相加。

核心主张　即使未知分布由标准高斯经单隐藏层 ReLU 网络推送得到，且每个输出坐标只使用对数级数量的 ReLU、权重受多项式界约束，也存在多项式时间统计查询（SQ）算法无法学习的最坏情形。

### 1. 相对最接近前作的推进　3 / 4

保留意见　引言把已知的 SQ 困难实例推进到了更浅、更小的网络，但没有刻画困难性从何种深度和规模开始出现，也没有证明这一推进适用于 SQ 之外的算法。

改写建议　用相同的输入维数、网络深度和权重限制，把前作下界与本文下界并排说明。

> **I0081 · 字符 0–219**　When $x$ is Gaussian, the aforementioned work of \[CGKM22\] derives hardness for learning two-hidden-layer networks with polynomial size for all SQ algorithms, as well as under cryptographic assumptions \(see also \[DV21\]\).

> **I0082 · 字符 0–125**　It is not hard to show \(see supplement\) that this lower bound immediately implies a lower bound for the unsupervised problem.

> **I0026 · 字符 0–282**　We show there is no polynomial-time statistical query \(SQ\) algorithm which can learn the distribution of $f\\left\( g\\right\)$ , when $g \\sim \\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ and each output coordinate of $f$ is a one-hidden-layer neural networks of logarithmic hidden size.

> **I0034 · 字符 0–223**　- Any ${SQ}$ algorithm which can distinguish between ${D}\_{f}$ and $\\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ with high probability for all $f \\in \\mathcal{F}$ requires ${d}^{\\omega \\left\( 1\\right\) }$ time and/or samples.

### 2. 机制为何解决限制　2.5 / 4

保留意见　引言说明了如何在压低权重的同时保持低阶矩，但所选证据没有接全从一维矩匹配到保持小规模的高维困难实例这一环。

改写建议　在保持低阶矩的构造后补一句，交代怎样嵌入高维网络而仍满足规模限制。

②项参考　②项可用评测设计怎样区分备选解释、定理依靠什么条件或观测怎样排除混杂来说明。请勿为了提高这一项而虚构新机制。

> **I0049 · 字符 0–239**　\[DKS17\] showed that if $D$ ’s moments match those of $\\mathcal{N}\\left\( {0,1}\\right\)$ up to some degree $m$ , then under mild conditions, any SQ algorithm for this task requires at least ${d}^{\\Omega \\left\( m\\right\) }$ queries \(Lemma 3.3\).

> **I0061 · 字符 0–115**　It is not hard to ensure the existence of such $f$ with essentially infinite weights \(Corollary 4.2 and Lemma 4.4\).

> **I0063 · 字符 0–193**　We design and analyze a certain ODE which defines a one-parameter family of perturbations to $f$ , such that the low-degree moments of the corresponding pushforwards remain unchanged over time.

> **I0064 · 字符 0–209**　By evolving along this family over an inverse-polynomial time scale, we obtain a network with polynomially bounded weights whose pushforward matches the low-degree moments of $\\mathcal{N}\\left\( {0,1}\\right\)$ .

### 3. 核心主张与证据的匹配　3 / 4

保留意见　结果支持的是 SQ 模型中存在困难族的最坏情形结论，不支持一般计算不可解，也没有给出与下界匹配的上界。

改写建议　分别写出学习下界与高斯检验结论所需的输出维数和误差条件，给出对应定理编号。

> **I0026 · 字符 0–282**　We show there is no polynomial-time statistical query \(SQ\) algorithm which can learn the distribution of $f\\left\( g\\right\)$ , when $g \\sim \\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ and each output coordinate of $f$ is a one-hidden-layer neural networks of logarithmic hidden size.

> **I0032 · 字符 0–158**　- For all $f \\in \\mathcal{F},{\\mathrm{d}}\_{\\mathrm{{TV}}}\\left\( {\\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\) ,{D}\_{f}}\\right\) = \\Omega \\left\( 1\\right\) ,{}^{1}$

> **I0033 · 字符 0–119**　- Every output coordinate of $f$ is a sum of $O\\left\( {\\log d/\\log \\log d}\\right\)$ ReLUs, with poly\(d\)-bounded weights.

> **I0034 · 字符 0–223**　- Any ${SQ}$ algorithm which can distinguish between ${D}\_{f}$ and $\\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ with high probability for all $f \\in \\mathcal{F}$ requires ${d}^{\\omega \\left\( 1\\right\) }$ time and/or samples.

### 4. 问题分量与推进杠杆　2 / 4

保留意见　下界说明允许输出任意近似分布也不能绕开这一 SQ 障碍，但引言没有展示它如何在不同任务中产生可核查的下游结果。

改写建议　说明下界排除了哪一类统计查询学习器，并写出这些学习器可用的精度与查询预算。

> **I0009 · 字符 0–132**　The learner is given $n$ samples from $D$ , and their goal is to output the description of some distribution which is close to $D$ .

> **I0026 · 字符 0–282**　We show there is no polynomial-time statistical query \(SQ\) algorithm which can learn the distribution of $f\\left\( g\\right\)$ , when $g \\sim \\mathcal{N}\\left\( {0,\\mathrm{{Id}}}\\right\)$ and each output coordinate of $f$ is a one-hidden-layer neural networks of logarithmic hidden size.

> **I0036 · 字符 0–250**　Note this implies hardness even of improperly learning such pushforwards: not only is it hard to recover the parameters of the network or output a network close to the underlying distribution ${D}\_{f}$ , but it is hard to learn any distribution close

> **I0037 · 字符 0–14**　to ${D}\_{f}$ .

## 正文风险自查清单

以下问题供作者和编辑回查原稿。高风险项列出需要验证的条件，排序分只取自引言。

引言承诺　There is a family of small, one-hidden-layer ReLU Gaussian pushforwards that are a constant total variation distance from a standard Gaussian, yet no efficient statistical query \(SQ\) algorithm can distinguish all members from that Gaussian.

> **A009 · 字符 387–453**　yet no efficient SQ algorithm can distinguish them from a Gaussian

引言承诺　The distinguishing lower bound also rules out efficient improper learning in the SQ model: allowing the learner to output a distribution outside the network class does not avoid the lower bound.

> **A010 · 字符 5–72**　this implies hardness even of improperly learning such pushforwards

引言承诺　A finite-time ODE perturbation yields a ReLU network with polynomially bounded weights while preserving the low-degree moments of its Gaussian pushforward.

> **A016 · 字符 239–322**　the low-degree moments of the corresponding pushforwards remain unchanged over time

### 跨设置与消融

**次要提醒（行文澄清或笔误修补即可）**

平滑后仍能分离的结论在哪些噪声尺度和矩阶上成立？

核查动作　把噪声尺度随矩阶变化的条件写进界中，并列出固定尺度下能得到的结论。

> **B0132 · 字符 12–80**　we convolve a suitable scaling of the pushforward by a thin Gaussian

### 推导与设计严谨性

**次要提醒（行文澄清或笔误修补即可）**

式（2）改写时，对角因子的次序可能写反。现有文字只够定位这个疑点。

核查动作　从同一行约束重新代入简化后的速度式，并核对初值。若是排印次序问题，给出更正及其不影响后续界的理由。

> **B0107 · 字符 228–253**　Then \(2\) is equivalent to

**主文未展开该补充细节**

可逆性和连续性的辅助推导指向补充证明，主文未展开该步。

核查动作　给出附件的引理号，并在主文写明调用它所需的条件。

> **B0116 · 字符 458–482**　Fact 2.1, see supplement

### 基线公平性与隐性代价

**主文未展开该补充细节**

与先前两隐层结果比较时，从监督到无监督下界的传递步骤指向补充材料。

核查动作　标明该归约的位置，并并列列出两种设定的网络大小与查询精度。

> **B0030 · 字符 659–760**　\(see supplement\) that this lower bound immediately implies a lower bound for the unsupervised problem

### 证据与承诺匹配度

**高风险（可能动摇核心主张，须重点核实）**

用复制输出坐标扩大维数后，是否仍能得到引言所称的高斯不可区分性？若这种扩维改变了检验问题，较高维的承诺需要另外论证。

核查动作　把学习下界与对高维高斯的检验结论分开陈述，检验复制坐标后的联合分布是否仍满足后者假设。

> **B0056 · 字符 1549–1611**　by a padding argument \(i.e. by duplicating output coordinates\)

<details><summary>技术审计与回执</summary>

引言匿名检查　已核对归档门禁与来源。完整度　已核对归档门禁与来源。

已绑定归档匿名稿与材料门禁。分项及保留意见取自原答；样板的中文改写建议和核查问句由编辑整理。

正文匿名检查　已核对归档门禁与来源。完整度　已核对归档门禁与来源。

同版全文及其配图已通过历史材料门禁。本次按原正文块号复核。逐字定位与判断是否正确分别核算。

唯一回指　24 次文字引用通过，0 次图像引用按图块及文件指纹通过，0 次未通过。多项共用一处时分别计次。

本次新增　输入 0 tokens，输出 0 tokens，费用 $0。

编号 V1 · 历史回执 · gpt-6.2-sol Batch / medium　输入 7624（含缓存读 3729、写 3892），输出 1271 tokens，用量折合 $0.01140945。

V3 引言立靶 · 历史回执 · gpt-6.2-sol Batch / medium　输入 3978（含缓存读 0、写 3975），输出 491 tokens，用量折合 $0.00742675。

V3 正文四项 · 历史回执 · gpt-6.2-sol Batch / medium　输入 24317（含缓存读 1658、写 22656），输出 2103 tokens，用量折合 $0.0389209。

</details>
