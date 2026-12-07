# 同届论文分档回测

双击 [report.html](report.html) 可离线阅读并试算。页面上传文件只在本地内存中处理。量化目标是预测同一会议届已录用稿的官方展示档次。

## 用归档数据重新计算

只从已交付的统计结果重建离线网页，在仓库根目录运行 `.venv/bin/python scripts/peer_tier/render.py`。要从逐篇记录重新计算排对率、区间和全部图表，运行下列命令。

以下命令在仓库根目录执行。统计使用 Python 3.12、NumPy 2.5.5 和 SciPy 1.18.1。此路径只读取本报告内的逐篇资料，无需账号、PDF 或模型额度。空白环境可用 `uv run --python 3.12 --with numpy==2.5.5 --with scipy==1.18.1 python …` 替换 `.venv/bin/python …`。

```sh
.venv/bin/python scripts/peer_tier/score.py
.venv/bin/python scripts/peer_tier/reader_results.py
.venv/bin/python scripts/peer_tier/describe.py
.venv/bin/python scripts/peer_tier/areas.py
.venv/bin/python scripts/peer_tier/controls.py
.venv/bin/python scripts/peer_tier/empirical_power.py
.venv/bin/python scripts/peer_tier/verify.py
.venv/bin/python scripts/peer_tier/render.py
```

## 让一个已经冻结的预测参加回测

每行形如 `{"id":"论坛 ID","score":73}`。论坛 ID、官方档次和来源链接均见 [逐篇外部结果](papers.jsonl)。先规定会议届、可用输入、分数方向、缺测规则及候选总数，再评分。标分更高代表预计获得更高档次。以下示例只使用最后一批的实际有效答卷，具体批次见 `reader_results.json` 的 `portable_forecast_phase`。命令的分母覆盖完整 2026 届，缺失上下界会很宽。报告中盲读实验的分母则是事先抽取的各批论文。

```sh
.venv/bin/python scripts/peer_tier/score.py --predictions reports/peer_tier_benchmark/reader_forecasts.jsonl --editions 'ICLR 2026'
```

要比较在同一批纸面预测上预先指定的多个候选，每行改为 `{"id":"论坛 ID","scores":{"base":73,"candidate":77}}`，缺测用 `null` 明示。各列使用相同的完整论文交集，置换时整行一起移动，保留分数间的相关性。`maxT_p` 针对“高于随机”的多候选检验。`paired_ci` 是相对指定基线的按论文配对区间。从很多候选里选出的增益，仍须独立复验。

```sh
.venv/bin/python scripts/peer_tier/compare.py predictions.jsonl --edition 'ICLR 2026' --baseline base
```

在一届结果尚未公布时，把整份预测、论文名单、缺失规则和全部候选列的 SHA256 留给有独立时间记录的保管方。公布后先核对指纹，再进行回测。本地文件时间或可以自行改写的 Git 作者时间无法独立证明预测先于结果。已公开的 2026 届用于回顾性检验。

## 外部结果从哪里来

ICLR 使用主会程序里每篇论文的决定字段和 OpenReview 论坛 ID。程序中的独立口头场次可能再列一遍论文。保留每篇对应的基础论文事件，并与 OpenReview 的归档状态复核。2026 届 5,691 条活动中有 5,353 条主会论文记录，两条 Poster 的另一来源显示 Withdraw，进入缺测范围。区间按论文重抽样 9,999 次，同档论文有放回抽取。2026 全届计入 224 篇 Oral 和 5,127 篇 Poster。人类评审分参与了会议决定。各届早期均分取该篇真实已填评分，零值不在正式评分刻度内，按缺失处理。[数据来源与文件 SHA256](sources.json) · [官方 2026 年日程](https://iclr.cc/Conferences/2026/CallForPapers) · [主席团对当年流程的说明](https://blog.iclr.cc/2026/03/31/a-retrospective-on-the-iclr-2026-review-process/)

旧引言分来自已指定的主读者记录。逐条核对五项和总分，保留第二位读者与双人均分。历史 400 篇白名单中 40 篇拒稿不在本题目标内，ICLR 2023 的 120 篇开发记录独列，余下四届共 240 篇。历史 PDF 中包括发表稿。下列从源重建的可选命令需要外网、zstd、原历史档案和本机 `local/historical400`。原历史档案位置与文件指纹固化在脚本中。仅复算结果用前一节的命令即可。

```sh
.venv/bin/python scripts/peer_tier/fetch_public.py
.venv/bin/python scripts/peer_tier/assemble.py
.venv/bin/python scripts/peer_tier/early_provenance.py
.venv/bin/python scripts/peer_tier/areas.py --rebuild-labels
```

## 模型和原稿如何复跑

模型为已登录第一方 CLI 的 `gpt-6.2-astra`，推理档 `high`，脚本每篇新建独立会话，关闭工具、联网、仓库上下文和记忆。另行复跑可能消耗额度，服务端输出可能变化。已收到的模型原答、引文、是否认出、输入指纹、用量和工具轨迹写在各阶段的 `*_readings.json` 中。运行一次中断后可以利用匹配请求指纹的本机缓存恢复。

原稿按可核查的会前匿名存档纳入。优先依据已冻结的 PDF、唯一标题和首页的匿名投稿标记，再定位完整引言。若后出的文件与会前附件 SHA1 相同，也允许作为同一原件。11 月和 12 月的存档不保证是 9 月最初提交的同一字节版本。原稿与临时材料位于忽略提交的 `local/peer-tier-benchmark/`。正文恢复依赖 Poppler、PyMuPDF 2.2、Pillow 13、PyArrow（处理索引时）和 jsonschema。可按 [匿名稿 11 月索引](https://huggingface.co/datasets/davidheineman/iclr-2026/tree/4722a68aee23c0cf5b3543760bbea5cee4b09ffa)、[11 月 17 日匿名稿](https://huggingface.co/datasets/simon123905/iclr2026/tree/01722494ed71e7fd674e4d36ab8db759ed982b67)、[两份 12 月归档及修订号](source_supplement.json) 核查来源。

```sh
.venv/bin/python scripts/peer_tier/originals.py
.venv/bin/python scripts/peer_tier/originals.py --december
.venv/bin/python scripts/peer_tier/originals.py --coverage
.venv/bin/python scripts/peer_tier/prepare_readers.py --per-tier 20
.venv/bin/python scripts/peer_tier/input_audit.py pilot
.venv/bin/python scripts/peer_tier/blind_read.py smoke
.venv/bin/python scripts/peer_tier/blind_read.py pilot
.venv/bin/python scripts/peer_tier/blind_read.py repair_smoke
.venv/bin/python scripts/peer_tier/repair_sources.py repair_pilot
.venv/bin/python scripts/peer_tier/input_audit.py repair_pilot
.venv/bin/python scripts/peer_tier/blind_read.py repair_pilot
.venv/bin/python scripts/peer_tier/quote_audit.py
.venv/bin/python scripts/peer_tier/repair_sources.py margin_pilot
.venv/bin/python scripts/peer_tier/input_audit.py margin_pilot
.venv/bin/python scripts/peer_tier/blind_read.py margin_pilot
```

第三次先导达到登记门槛后，依次运行 `repair_sources.py margin_main`、`input_audit.py margin_main` 和 `blind_read.py margin_main`。每期来源和入选名单先锁定，六篇固定抽样渲染图在 `local/peer-tier-benchmark/qa/<阶段>/contact.png`。前两版失败原因与新稿修复边界均保留，全部阶段累计最多 400 篇实验稿。额外的名单外测试使用同一篇旧开发稿。

初始基线为 `36eecc6`。主回测、读者规则、原提示、来源补充、第二次先导、第三次先导与扩样分别登记于 `6bd4d63`、`a5e6c51`、`8648290`、`1a06730`、`79709e1`、`2827b38`。最终 266 篇的名单和输入指纹在启动该批任何模型调用前锁于 `f379430`。

独立复算核对 8 个输出文件的完整 SHA256，包括交付的 HTML。断网状态下在桌面和手机尺寸实测了真实分数文件上传、缺分处理、错误输入、图表、字体和链接。[可下载的核验结果](verification.json)
