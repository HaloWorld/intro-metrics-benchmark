# Targeted introduction-rubric pilot

This closed v1.2.0-line study paired the frozen introduction rubric with a targeted V1.5 adjustment on 60 development papers. Rebuild the comparison with `.venv/bin/python -B -m evaluation.rubric_v15_pilot --analyze`.

The historical study environment and private inputs are described in the [replay notes](../reliability_audit/README.md#historical-replay-environment).

## Stage 2B-micro · V1.5 靶向边界验证

在 Stage 2A 预先选定的 60 篇上，将冻结 V1 的首两轮原回执与 V1.5 的两轮独立评分配对。运行产物统一保存在 `local/rubric-v15-pilot/`。本次只验证微调，留出验收另行实施。

## 材料与请求

Stage 2A 封存的 papers.json 和 v1.json 逐字节复制。40 篇顶会稿在 ICLR-2023 按录拒各 16 篇、ICLR-2025 各 4 篇。20 篇 CCF 按四档各 5 篇。方法、理论、实证、资源分别 15、16、15、14 篇。抽样没有使用重跑分歧作为入选条件。验证引文还要使用 Stage 1 已封存的全文定位文本和句尾合并映射。人类均分复用 EDA 已核实的早期数值评审，用 screen 白名单及联合指纹逐条对齐，只为入选顶会稿保留均分与评审数。模型只看到与 V1 相同的匿名编号块。

请求从产品 request_for("v1", ...) 生成，整份正文先与 Stage 1 登记的请求指纹比对，再仅替换开发者提示词中唯一出现的量表文本。去掉三段增补后须逐字恢复原量表。④定义与示例、Schema、单维 1–4 句、support_roles、half_step_zh、4,000 个输出 token 上限、产品模型和 medium 推理沿用原设置。回执实际走 Stage 1 同款硬核验，即产品 intro_result、Evidence.locate 与 rubric.accepts。不同轮次复用同一回执编号的两个槽位均作 API 缺测，回执费用仍保留。

两批分别登记 60 个独立请求，一次加锁预留两轮全部费用，上限 US$8。估算沿用产品研究中的 1,200 个输出 token 假设，保守额按序列化字节数加 512、最高适用输入价和完整输出上限计算。仅在原文、冻结定义和预留核验通过后提交。已取得服务端编号后可从原批次继续查询下载。

## 复现

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=local/reliability-audit-v1/deps
.venv/bin/python -m pytest -q -p no:cacheprovider evaluation/rubric_v15_pilot/test_pilot.py
.venv/bin/python -m evaluation.rubric_v15_pilot --dry-run
.venv/bin/python -m evaluation.rubric_v15_pilot --submit
.venv/bin/python -m evaluation.rubric_v15_pilot --analyze
```

## 事前统计口径

- 两版各两轮均有效的共同论文进入评分对比。缺测率和费用保留全 60 篇、每版 120 个槽位。用种子 20261210 做 10,000 次论文级配对 bootstrap，固定届次×录拒及 CCF 四档八个抽样层，各轮、版本和分项使用相同权重。区间取 2.5% 和 97.5% 分位。缺测可达界另列，无法从观测收紧的非线性量给参数范围。每个指标的有效重复数在 JSON 中。
- SEM 为两轮总分差平方均值的一半开方。ICC 为单因素随机效应 ICC(1,1)，噪声比用 SEM 除以估计的篇间标准差。L1 为四项差的绝对值之和。抵消分别以全部有效重测及总分相等的重测为分母。八条边界沿用 EDA，任何长跳经过的每条半分边界均计一次，每篇每维每条界最多一次。关注四处为①1.5↔2、①2↔2.5、③1.5↔2、②1.5↔2。补稿三档按各轮四个原分低于 2 的项数分为 0、1、2 项及以上。
- 稿型表以每篇两轮总分、②分的均值为单位。②另报篇均低于 2 和逐轮低于 2 的比例。稿型增量模型控制语料×实际届次×原始档次；另报同时控制载体的 EDA 同口径模型。以稿型带来的残差平方和降幅除以不含稿型模型的残差平方和，使用 EDA 原实现的 499 次层内 Freedman–Lane 残差置换、加一校正 p 值，并给两版配对重采样差。原研究的 12.3% 来自另一分母。
- 外部 AUC 在每轮按共同论文计算后取均值，同分计半。顶会只做届内录拒比较，CCF 汇集各不同分区论文对并标为探索。硬伤各档的录用比例以两轮分档频率给每篇总权重一；另列各档录用与总评分轮数。每层录拒数量来自抽样配额，比例用于比较梯度。四维分布按共同论文每轮等权，使用半分格、9 档归一化熵。沿用单档占比 80% 作为近似常数的描述线。④的条件信号采用 EDA 口径：顶会录用控制其余三维及届次，早期人类均分与各维在届内标准化后控制其余三维及届次。使用同篇首两轮均值，各次重采样重新拟合，也报告各维偏相关及额外解释总方差。
- 进入留出验收须同时满足热点跨界下降且 ΔSEM≤0、ΔICC≥0，同届录拒总分平均 AUC 的点差≥−0.02，以及缺测率差 95% 区间下限≤0。全部差值取 V1.5 减 V1。热点逐项和四处合计均预登记。“合计严格减少”“各处不升且至少一处下降”“四处各自严格减少”并列显示，事前选定的主口径可在本批 hotspot-choice.json 登记；若口径未指定且结论不同，则保留分歧。门槛只产生下一阶段建议。已经用过的 60 篇不是独立留出验证。
