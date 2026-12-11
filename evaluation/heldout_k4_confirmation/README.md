# Introduction-only confirmation study

This closed v1.2.0-line study repeated the frozen introduction reader on the historical 200-paper confirmation cohort. It is a separate cohort from the unopened 600-paper full-text test set. Replay saved reads with `.venv/bin/python -B -m evaluation.heldout_k4_confirmation --analyze`.

The historical study environment and private inputs are described in the [replay notes](../reliability_audit/README.md#historical-replay-environment).

## 冻结 V1 永久留出集复验

本目录是 Stage 3 的独立实现。运行产物位于 `local/heldout-k4-confirmation/`。200 篇均来自历史初稿的 confirmation 名单，匹配盲号、届次、原文 SHA-256、不同稿件身份后使用产品 `source.prepare(..., "intro", anonymity="author")`。在共享引言流中先解析编号前缀，白名单外的 JSON 不解码。包含风险块的稿件保留；命中超过 20 篇则整项暂停。外发仅使用产品 V1 构造的匿名编号引言及冻结的标准。所有输出落在本批目录。

## 运行

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=local/reliability-audit-v1/deps
.venv/bin/python -m pytest -q -p no:cacheprovider evaluation/heldout_k4_confirmation/test_confirmation.py
.venv/bin/python -m evaluation.heldout_k4_confirmation --dry-run
.venv/bin/python -m evaluation.heldout_k4_confirmation --submit
.venv/bin/python -m evaluation.heldout_k4_confirmation --analyze
```

预检封存名单、每一槽请求指纹与费用、完整统计代码、产品标准、分析口径和过线数值。一次锁定一整波的四批费用。每波每个槽使用唯一编号，服务端任务及输入文件按批次内容散列防重。断线后用相同命令恢复已有任务。A 波全部原始回执及验证分数封存且实际用量结算后，达到“已花加 B 波全额预留 ≤ US$60”才提交 B 波。A 波金额尚待核对时保留未知槽预留。只有八轮完整登记并封存后才开放人评关联。源评语和数值核验文件均按 200 篇先筛盲号，再核对评语 ID、版本时间、来源和原文指纹，晚于或等于作者首次回复及未核实的评分排除并计数。引用与格式使用产品 `intro_result` 和 `rubric.accepts`。重复的同篇回执在全八轮连同首次出现一并计入 API 缺测，费用保留。

## 事前分析约定

- 以论文为单位联合重采样 A/B 的所有评分、标签、票数及成本。固定届次×原始档次，种子 20261211，10,000 次，报告 2.5% 和 97.5% 分位及有效重复数。95% 单篇总分误差半宽按约定的 1.96×SEM 计算。SEM 是两组均值差平方均值的一半开方，MPAD 是绝对差均值，ICC 是两次独立组均值的一因素随机效应 ICC(1,1)。≥0.5、≥1 分跳分含等号，单侧 95% Clopper–Pearson 上限独立于 bootstrap。未知可取两个端点，跳分另报告所有缺测都跳的精确上限。无法进一步收紧时给全参数范围。
- 前一、二、三轮分别要求 1/1、2/2、3/3 有效；K=4 主口径要求 ≥3/4，补报 4/4。有效总分及各维各自平均。四维均值用未舍入的数判断 <2，补稿建议分为零、一、至少两处。单一组的代表轮最小化四维绝对距离，同距选最早轮。按维报告极差 ≥1 或同时落在 2 两侧（<2 与 ≥2）的提示。总分极差另列。组均值决定展示分数和建议，代表轮提供对应文本证据。
- 同届录拒纳入该届所有录用档；同届 Oral–Poster 只纳入这两档。仅统计同届可比对，同分计半，每对等权。K1 八个单轮的指标等权平均；K3、K4 分别报告 A、B 及两组等权平均。比较 K3/K4 与 K1 时逐一在新预测与相应单轮同时有效的相同论文上算差，再等权平均（每个组分别与八个单轮相比）。K4−K3 同组配对，另列 B−A。点估计分母、全缺测界和只补入认出缺测对的界限在汇总中。早期均分只用核验版本，先届内标准化再相关，Spearman 先按每次重复样本重算届内并列平均秩。单届常数变量的标准化取零。硬伤梯度分届、分 A/B，以论文计数。只有录用的届次保留梯度及相应限制。
- 稿型沿用封存名单。A/B 独立报告 K4 总分、四维的线性插值分位数。仅对两组都出分的论文以稿型附加解释的残差比例重估 EDA 的系统偏移，分别控制届次×档次、再控制载体，499 次同层 Freedman–Lane 置换。以 EDA 联合开发样本的原始五个簇中心和四维标准差固定分配最近中心，描述簇3的四维、理论和实证稿占比相对可用全体的差及逐篇“仅②低于2”频率，不在留出集重选簇。相关现象只作解释。
- 全部 1,600 个槽位保留；REDACTION 是引文/格式失败的子集。缺测率分母按槽与论文分别计算。“涉及至少一次”可跨类别重叠。费用为回执用量按产品价格核算，计入已计费的无效回答；Sync 为同样用量并发的价格折算。K1 单篇平均费用用八个单轮，K3/K4 用独立两组整组费用的均值。
- Go 使用产品 ≥3/4 口径。误差要求半宽 <0.5 且 SEM <0.255，或 ≥1 分跳分的单侧精确 95% 上限 ≤3%。补稿翻转率双侧 95% 区间上限须 <6%。K4 两组平均同届录拒 AUC 的 95% 区间下限须 >0.5，和 K1 八轮平均的配对点差须 ≥0。A、B 各自可用率点估计均须 ≥95%。四项同时通过为 Go，其他情况为 Conditional Go，报告逐项点明使用限制。不同误差、外部区分与缺测的指标各自维持登记的分母。
