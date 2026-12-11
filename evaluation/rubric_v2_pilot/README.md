# Introduction checklist pilot

This closed v1.2.0-line study compared a 16-item introduction checklist with frozen V1 scores, including two-read stability. Rebuild the archived comparison with `.venv/bin/python -B -m evaluation.rubric_v2_pilot --analyze`.

The historical study environment and private inputs are described in the [replay notes](../reliability_audit/README.md#historical-replay-environment).

## Stage 2A 客观核查清单快筛

比较冻结 V1 与 16 条引言清单的分布、两轮重测、外部分组、缺测与费用。研究目录独立，原始引言、登记、回执、账本与报告保存在 `local/rubric-v2-stage2a/`。数据入口只读取 Stage 1 已封存的论文、名单和校验后的历史回执。正式留出材料不参与。

## 执行

在仓库根目录使用已安装的离线依赖，禁用字节码写入。以下命令对应离线验收、预登记、执行与离线再分析。

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=local/reliability-audit-v1/deps
.venv/bin/python -m pytest -q -p no:cacheprovider evaluation/rubric_v2_pilot/test_pilot.py
.venv/bin/python -m evaluation.rubric_v2_pilot --dry-run
.venv/bin/python -m evaluation.rubric_v2_pilot --submit
.venv/bin/python -m evaluation.rubric_v2_pilot --analyze
```

固定种子 20261210。在规定配额内，打乱按论文编号排序的候选，轮流从各层选稿，优先平衡稿型，再兼顾不同载体。抽样只使用编号、届次、档次、稿型和载体。保留识别稿、缺测稿和带脱敏标记的论文。V1 取同篇原有 r1、r2 两份回执。V2 的 user 消息与 Stage 1 同样序列化为仅含 introduction 的编号块。另附同一套开发者指令。论文身份、组别、成绩和轮次不会进入模型正文。

两批按整步预留，分别使用产品 Batch 传输。独立请求编号在服务端区分两轮，正文指纹可完全相同。实际回执编号重复时涉及槽位全部计 API 缺测。有效或失败的回执都核算用量。未知账单继续占用预留。断点恢复使用原批次身份。常规估算按离线词表估计输入和 2,200 个输出 token，保守预留使用正文 UTF-8 字节数加 512、最高适用输入价和 5,000 个输出 token。上限 US$10。

## 评分与引文

检查对象按顺序为主张、范围限定、四柱的 16 条事实。模型给布尔值、编号和事实依据。所有分数和两种底线由程序计算。API 使用严格对象 Schema，本地额外检查布尔值与编号个数的条件关系。每个列表内编号唯一，同一原句可分别支持不同项。程序对所有正项、负项及范围限定所引编号调用产品 Evidence.locate，逐字验证完整编号块和跨块唯一性。出现错误时整篇该轮缺测，脱敏引文失败单列。程序验证引文身份，事实是否充分支持判项仍是读者判断。

## 预登记统计

- 按论文重采样 10,000 次，共用同一份重采样权重。固定 ICLR 届次×录拒与 CCF 分区八个抽样层。两个版本和同篇两轮永远一起抽取；每张表记录有效篇数、缺测及相应界限。置信区间为百分位区间。
- 原子项通过率先在篇内平均可用轮次，再在篇间等权平均。翻转以两轮均有效的论文计。录拒及 CCF 高低组通过率差以两组论文等权均值之差计算。原子项录拒 AUC 按同届逐轮计算后平均。比率界限保留两轮全体登记槽位。
- 两版分布、稳定性及跨档区分度的主表取四个评分全部有效的共同论文。分布按每篇两轮实得分各占一半，报告总体标准差、离散经验 IQR 与直方图。归一化香农熵除以各自合法档数的对数，并附相同半分格的熵，便于识别档位数量的影响。柱分拥挤和总分原始波动均与这 60 篇的 V1 比较。首轮报告中的 67% 与 87.5% 只作背景。
- 两轮 SEM 是篇内差的平方均值除二再开方。SD_between 取单因素随机效应模型估计的篇间标准差，即 max(0,(MS_between−MS_within)/2) 的平方根。ICC(1,1) 保留负估计。篇间估计为零时噪声比无定义。分项抵消分母有全部重测对与总分恰相等的重测对两种。
- 录拒 AUC 在届内汇集所有可比对，CCF 有序 AUC 汇集所有不同分区对，同分计半并另报。主指标为两个独立单轮 AUC 的均值。配对差逐个重采样副本相减。两轮均值与每轮结果均输出。CCF 的 20 篇仅供探索。丢失评分的可比对分别取 0 与 1 给保守界，差值使用相同可比对。非线性统计若缺测，用其参数可达范围给保守界，无有限上界单独表示。缺测率按每篇两个登记槽位计算，同时报告两轮齐备率。Sync 价格仅按实际 Batch 的相同用量折算。
- 四项判线同时通过才标 Pass。④ 最大单档占比须小于 65%。稳定性要求 ICC 点估计不降低且噪声比点估计降低，或指定底线翻转率差的双侧 95% 区间上端低于零。录拒仅用 V2 total 对 V1 total，两种子分不参与择优。缺测率差的 95% 区间下端高于零判 Iterate。小样本未检出缺测率升高无法证实等效。阈值、AUC 可选判线及底线定义在 decision.json 登记；用户指定的主口径记入本批 decision-choice.json。若多种口径尚未定主次，报告给出全部结果及口径一致的结论。
