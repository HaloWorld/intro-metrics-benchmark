# 离线复算与数据边界

## 复算历史体检

在仓库根目录运行以下命令。`summarize` 只读已提交的历史稿输入、原答及体检登记；不访问网络，不会发起新调用。Python 3.12 和基础依赖 jsonschema 即可。每项原句逐字符（包括大小写和标点）核对，在引言内存在唯一位置才算通过。

```sh
uv sync --locked
uv run --no-sync python scripts/reviewer_criteria/pilot.py summarize
uv run --no-sync python scripts/reviewer_criteria/pilot_report.py
uv run --no-sync python scripts/reviewer_criteria/verify_pilot.py
```

[四项细则](candidate.md) · [样本及规则登记](historical_pilot/lock.json) · [匿名输入及来源](historical_pilot/inputs.jsonl.gz) · [模型原答](historical_pilot/readings.jsonl.gz) · [定位与有效性逐篇核查](historical_pilot/papers.jsonl.gz) · [统计结果](historical_pilot/results.json)

独立验证会在只含历史材料的新临时目录中复算四个输出文件的完整 SHA-256，并检查每个成功请求的本地调用记录。[离线验证](historical_pilot/verification.json)

`3f96c64` 在评分前锁定本次历史体检。源群体是此前列为研发数据的 ICLR 2023 稿件。使用可追溯至投稿截止时的匿名 Markdown 原稿。先排除本轮审稿文本归纳或原句案例用过的论文，仅对论坛 ID 做固定哈希排序。正选 24 篇，另登 6 篇候补。只有前 24 篇的有效数低于 20 才逐篇启用候补。没有用官方分档选配样本或计算排名。平局率使用两篇不同有效稿组成的全部无序对。报告的 0、1、2、3 分计数和总分分布只取有效稿；格式、引文与缺测的分母另列。

如要重新发起历史盲读，先安装项目 `ingest` 依赖和与上一轮一致的 Codex CLI 0.172.0，确保已登录且有额度，再运行 `.venv/bin/python scripts/reviewer_criteria/pilot.py read`。模型为 `gpt-6.2-astra`、`high`，每篇一段引言，在全新临时目录中单独请求，沿用仓库既有的隔离和缓存。历史数据源码在本机 `local/historical400/` 与 `local/corpus-historical400/` 时，可运行 `pilot.py register` 重建名单和输入。干净克隆直接使用已交付、已校验的输入。提供方的模型版本和输出会随时间变化。

## 历史审稿分析

```sh
python3 scripts/reviewer_criteria/history.py
```

[四届的中文分析](history.md)。这条命令仅使用 `data/peer_editions/historical/` 的开发审稿文字与原句材料，重新生成 `review_eras.json` 和逐条编码位置。分母先在每篇内平均审稿，再在每届各档内平均论文。另保留每份评论前 150 词的结果以便检查长度影响。2022–25 四届每届 20 篇最高档、20 篇 Poster。2023 的最高档在原始记录中称 Top-5%。`body` 是同届表单中允许的开放评述字段，排除分数与表单标题。关键词共现用于定位关注点，不能判断审稿人是否使用过 AI。

`history.py --from-archives` 可从本机已归档的 ResearchArcade、P0u4a 与项目此前核验的历史材料重建。用版本相同的 PyArrow 26.0.1；SHA-256 和逐条来源见样本。45 组论文与审稿原句还包含各自的源片段、字符位置及指纹。感谢 OpenReview 原审稿人、P0u4a、ResearchArcade 与 Re² 归档作者，各篇的使用条件见其来源。[历史审稿原始归档](https://huggingface.co/datasets/P0u4a/openreview_raw/tree/184da7f10bae9437cf6a5e5e7d2a503242b0a7bb) · [ResearchArcade](https://huggingface.co/datasets/ulab-ai/ResearchArcade-openreview-reviews/tree/179a53618432789fc26d235fa85cd69a889f5934) · [Re² 原稿来源](https://huggingface.co/datasets/Daoze/ReviewRebuttal/tree/0171bacee24a9d405792a32231dabcdb3788b365)
