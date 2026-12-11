# Reliability of the frozen introduction reader

This closed v1.2.0-line study measures repeatability and distinguishes variation in evidence selection from variation in grading. Replay the saved runs with `.venv/bin/python -B -m evaluation.reliability_audit --analyze`. The private contribution-type annotations are in `local/archive-research-pr1/inputs/ccf_types.tsv`.

## Historical replay environment

The study registration binds nine reader and standards files to commit `666d37b7a8a42877248c8888dbdd54818e55d254` on the v1.2.0 development line. For the original package layout, use a disposable working directory with the archived `evaluation/` code, and extract the reader there with `git archive 666d37b7a8a42877248c8888dbdd54818e55d254 publication_review | tar -x -C "$replay_dir"` from the repository. Provide the matching development inputs under that directory’s ignored `local/` and use the project Python environment. Run analysis on private working copies to preserve the original reports. The 600-paper test collection is unnecessary.

## 冻结 V1 引言评分可靠性体检

这项研究检验单篇评分能否重现、群体排序是否跨轮稳定，以及取证与判档各自带来多少波动。研究登记在首次主试前完成。代码只读产品评分器、冻结量表和开发集。原文、含证据包的回执、账本及报告存于 `local/reliability-audit-v1/`。

## 数据与先验分层

- `screen` 使用批准的 200 条名单。共享引言流先按行首盲 ID 筛选，只解析白名单记录，分别核对届次、名单 SHA、文本 SHA 和唯一性。四稿型沿用发布名单。另按固定种子 20261210 每型抽十篇，同型内优先覆盖迄今较少的档次、载体及其组合，再以带种子的散列打破平局。每篇最多入组一次。
- CCF 使用冻结 `reference_profiles.json` 中的开发清单指纹和请求来源记录，复用 `calibration.study.dev_papers` 核对 120 份原件并去敏。四个分区各 30 篇。历史登记请求和当前产品的编号口径分别留痕，当前送评统一使用产品 `source.prepare(..., "intro", anonymity="author")`。CCF 的来源均有 PDF 提取记录，正式标签为 PDF 提取文本。年份在 CCF 不承担顶会“同届”的含义。
- CCF 原清单没有稿型。按负责人授权，Codex 在评分前根据引言主要贡献离线补标。方法含系统、工具和研究框架；理论以证明或形式刻画为主；实证以测量、观察、比较或综述分析为主；资源以供复用的数据、基准或模拟平台为主。混合稿取作者主推的交付。清单逐篇保留原文散列和定位块号，便于复核。标注是单人判读；分数、档次、稿型、载体、轮次及子集身份均不进评分提示词。
- 修订前后小试、永久留出名单和 T 集不作为输入。含脱敏块的论文完整留在分母中，任何模型缺测都保留。产品本身的输入筛查如阻断送评，记为未送出的 unusable。
- 任何指纹不匹配、涉及脱敏块的论文超过全部 320 篇的 10%，或总保守预留超过 US$50，均在上传文件前熔断。同一论文多块命中只计一篇，风险扫描与实际引文失败分别报告。

## 执行与费用

在仓库根目录使用含产品依赖、NumPy 和 tiktoken 的 Python。本机已将这两项离线依赖及校验过的 o200k_base 词表放到新工作目录。其他环境可依照本目录的 requirements.txt 准备依赖，复制同一官方词表到工作目录的 tokenizer/ 缓存。程序先校验词表内容再构造编码器。

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="local/reliability-audit-v1/deps"
.venv/bin/python -m pytest -q evaluation/reliability_audit tests -o cache_dir=local/reliability-audit-v1/pytest-cache --basetemp=local/reliability-audit-v1/test-tmp
.venv/bin/python -m evaluation.reliability_audit --dry-run
```

`--submit` 会重新核对全部门禁，按五个独立 Batch 执行 840 次自由评分，等待并保存回执，再按判读轮次建两个独立 Batch。每个判读批含 E1、E2 各一次。两套证据各自的两次判读永远分属不同 Batch。各槽位的 custom_id 结合研究、语料、匿名论文标识和轮次；相同正文亦独立调用。各阶段按相同论文逐项检查 response_id，重复值涉及的全部槽位均计请求缺测。取证失败则其依赖槽位留空并报告，不递补论文。两次冻结判读均只收到匿名全文、核心主张、四组选句和范围/结果角色。专用 Schema 只收新的判断、理由及建议。程序回填证据后执行产品的 intro_result 和冻结 rubric.accepts。

费用按产品 Batch 费率计算，常规估算用离线 o200k_base 近似输入和每次 1,200 输出 token（历史开发批平均约 1,139）。估值不假定缓存抵扣。保守预留按序列化正文的 UTF-8 字节数再加 512 个框架 token、最高适用输入价和完整输出上限。首次计划给尚未产生的冻结证据另留 4,512 个输入 token；文本一旦形成即用实际序列化正文重算整步预留，不能由初估放行。只有第一次的费用是固定正文的预算界，第二步首次金额为计划预留。账本加锁，对同一步所有批次先整体预留，实际批次建成前确保总额在硬上限内。账单未知继续占预留。中断恢复使用相同槽位、正文和 Batch 身份；服务端建批状态不明时先对账。常规预估、预留、已知实花分列。

## 统计口径

1. 每篇论文是一个抽样单元。每个区间使用固定种子的 10,000 次论文配对 bootstrap，在语料×稿型×档次内分层，screen 另固定届次。一个论文的所有轮次、分项、证据与重判始终一起重采样。区间取第 2.5% 和 97.5% 分位；无有效分母返回缺测。稀疏或单篇层能提供的区间信息有限。分项与多组 AUC 都属于描述性比较。
2. 稳定性使用至少两轮有效的论文。先在篇内平均所有可用轮对，再等权平均论文。SEM 是平均成对平方差的一半的平方根，MPAD 是平均绝对差。ICC 用可用轮次的不等重复数单因素随机效应 ICC(1,1)，保留负估计；分别给全体、screen 及仅录用。百分位横跳根据冻结历史录用直方图的严格小于定义，用论文等权的轮对分布报中位数、P75、P90。底线恰好等于 2 属于通过；分区线恰好等于阈值归上侧。分数带按事先指定的首轮总分分为 <7.5、7.5 至 <8.5、≥8.5 和首轮缺测，解读时留意按首轮分组导致的均值回归。
3. AUC 中同分贡献 0.5，另报同分比例。screen 只对同届可比对计数；有序 AUC 合并所有高低档不同的可比对。CCF 按目录外<C<B<A 合并四档并另列三组相邻档。逐轮独立估计；轮间配对差只用两轮共同有效名单。报告使用的分位数为达到相应累积质量的最小值。
4. K1 是同一共同有效集上三次单轮指标的平均。K3 的两种聚合分分别按三轮总分均值与四个维度各自取三次中位再相加，区分度来自实际回执。每篇只有一个独立三联组，没有第二个三联组可直接测 K3 重测 SEM。均值 SEM 用独立同分布误差假设除以 √3。维度中位数的 SEM 用每篇三个完整向量的经验分布，枚举三个有放回观测的 27 个组合，方差采用 3/2 的有限样本缩放；该值是模型估算。正态近似下半宽 1.96×SEM/√K 严格小于 0.5 时求最小整数 K。底线翻转根据维度均值，枚举经验三点分布的多项概率，计算两次独立 K 轮聚合异侧的 2p(1−p)；在 K=1…60 内求首次严格小于 5% 的 K。超过上限单列右删失，三轮看不到的尾部没有获得验证。费用按同批实际 Batch 用量计算，Sync 按相同用量及产品 Sync 费率折算。
5. 保留核心主张逐字相同率。不同中文表述的语义同一性通过本机匿名复核表裁定，判断主结果、对象及限定是否相同。生成的模板只含两句与盲码；在 `claim-review.json` 写入 same 与简要理由，再用 `--analyze` 离线更新；未判项明确标出并纳入界限。四维精确一致比较有序编号列表，Jaccard 比较编号集合。E1=E2 要求主张、选句与角色全部相同。方差拆解在论文内嵌套两套证据与每套两次重判。两个套内样本方差取均值得到 MSwithin，两套均分差的平方在论文间平均得到 MSevidence；证据分量取 max(0,(MSevidence−MSwithin)/2)，并报其占两分量合计的比例。另报冻结减自由评分的配对平均偏移。证据变化可能涉及主张、范围角色或选句，整体归因到“换证据包”。
6. 各表区分登记论文、实送论文和有效论文数；原因以论文计数，可重复归入多类，并在 JSON 保留槽位计数。REDACTION 引文故障是整个 Schema/引文失败的子集。概率、均值、分位数和 AUC 按丢失值可达范围给界；ICC、差值和模型推算在有缺测时使用参数支持范围或明确无有限上界。区间反映抽样不确定性，缺测界反映不可观察结果。九档熵除以 log(9)；最大单档占比 ≥80%、跳半分概率 ≥40%、某维 AUC 区间下界 >0.5 分别触发“近似常数”“高噪声”“有区分信号”描述。观察所得区分度与具体论文的客观质量并非同一可识别量。
