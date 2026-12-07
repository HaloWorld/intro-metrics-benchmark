# 最后一次历史体检如何复算

在仓库根目录用 Python 3.12 和项目锁定的 jsonschema 运行。只要已提交的档案即可重建报告，离线复算不会新增模型调用。

```sh
uv sync --locked
uv run --no-sync python scripts/reviewer_criteria/pilot3_report.py
uv run --no-sync python scripts/reviewer_criteria/verify_pilot3.py
```

第一条 Python 命令检验登记指纹，逐段定位引文，合并逐项盲核与③的范围查漏，计算各档频数、所有无序论文对的平局和两套验收线。第二条核对原始调用记录，在只有本批和前两批必要历史材料的临时目录内禁用网络，重新生成报告、计数与逐篇证据并比对文件指纹。[逐篇结果](papers.jsonl.gz) · [精确计数](results.json) · [离线核验记录](verification.json)

## 还原抽样和计分

本次从已登记的 ICLR 2023 抽样框剔除前两批正选与候补。样本种子、逐次技术检查、源稿指纹、引言边界和实际发送的匿名输入均已登记。要在临时目录用已缓存原稿重建样本，运行以下命令；缓存缺失时会从固定版本的原始投稿归档按成员位置取回并验证。此命令不改写已登记的名单。[抽样顺序](selection.json) · [匿名引言与原稿指纹](inputs.jsonl.gz) · [事前登记](lock.json)

```sh
uv run --no-sync python scripts/reviewer_criteria/pilot3_sources.py verify-sources
```

每项等级换算成整数个半分，四项相加后除以二展示。每对有效论文只算一次。对同一份答卷，将每项先向下取整可得到“已完全满足的整数档”总分，用来查看半分拆开了多少同分、又新造了多少同分。上批 20.6% 和本批来自不同论文。各档等量取样，各档频数只用于本次量表体检，两条验收线均在评分前写入登记。

## 三类原始会话

- [评分原答](readings.jsonl.gz)中每篇只读自己的匿名引言。每项保留一句顶格保留，半分还须说明超过下档之处和欠上档的一环。③的 scope、results 索引从 1 起，可指向同一段引文。
- [选句独立复核](evidence.jsonl.gz)中每包只含同一维度最多四篇论文，逐项提供编号、原分及原选句。复核者看不到全篇、作者身份、读者解释或其他分项。
- [③范围查漏](scope_audits.jsonl.gz)中每包最多两篇，只给各自的匿名引言及③已选的范围句、结果句。核查员不见原分和其他复核意见。若有实质漏句，须标出原文及理由。未经逐字唯一定位的遗漏记录作未核实处理。以全体有效分项为分母，每项只计一次，③须同时过选句复核和范围查漏。报告保留只核选句和综合核查的两列。

各会话使用同型号 `gpt-6.2-astra`、high、`codex-cli 0.172.0`，分别启动隔离的无工具会话。在线入口依次是 `pilot3.py score`、`pilot3.py evidence` 和 `pilot3.py scope`，沿用已登录的仓库模型客户端及其 PyMuPDF 2.2 依赖。给定首次原答可以精确复算；重新向模型提问可能获得不同回答。[量表与判读办法](protocol.md) · [调用记录](attempts.json) · [完整体检报告](report.md)
