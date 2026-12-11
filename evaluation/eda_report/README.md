# Introduction-score exploratory report

This closed study of the v1.2.0 introduction-only line examines score distributions, repeatability and early reviewer agreement. Rebuild the private report with `.venv/bin/python -B -m evaluation.eda_report`. The case notes and the ten-read score summary live in `local/archive-research-pr1/inputs/`.

The historical study environment and private inputs are described in the [replay notes](../reliability_audit/README.md#historical-replay-environment).

## 引言评分的离线 EDA

从仓库根目录运行以下命令。它们使用现有 Python 3.12 和只读目录 `local/reliability-audit-v1/deps` 中的 NumPy 2.3.4。无需安装包、设置 API 密钥或启动服务。

~~~sh
.venv/bin/python -B -m evaluation.eda_report
.venv/bin/python -B -m unittest evaluation.eda_report.test_eda -v
~~~

打开 [交互报告](../../local/eda-report/report.html)，或阅读 [Markdown 全文](../../local/eda-report/report.md)。[15 幅独立 SVG](../../local/eda-report/figures/) 可以直接放大和导出。HTML 内嵌全部图、样式和程序，单独移走这个文件也能看图。附录可按样本、档次、稿型、载体、联合簇及盲号筛选登记的 320 篇。筛选同时作用于各图的论文散点，统计曲线和簇中心保留其图注中的分母。

## 数据边界与复现口径

- `guard.py` 列出所有可读取的实验文件。运行入口阻断套接字、外部子进程及输出目录以外的文件写入。输出在 `local/eda-report/`。本地调用账本中记载的金额属于原实验。
- 先从 Stage 1 名单建立完整的 200 篇 screen 盲号白名单。共享早评流有两种布局。程序只取每行首尾的 ID 字段，核对名单后才解码整行。数值来自单独的 `local/sol-v2-study-release/screen-human.jsonl.gz`，也先走同一过滤。保留论文盲号、届次、评审 ID、修改时间、来源、正文指纹均一致的记录。
- V1 的 320 篇有 840 个自由评分槽。第二步结果内含第一步副本，相同槽位只算一次。评分统计先取篇内均值；总分直接平均原始逐轮总分以保留同分和边界。V2 与 V1 排名对比只取同篇、同样的前两轮且两版四槽全有效。正文说明了其余分析各自的有效分母。
- V1 保留意见和 V2 失败定位来自相应阶段的 `groups/<批次>/receipts.json`。两级回执的请求 ID、响应 ID 和有效分均核对一致。冻结的 445 条参考记录只按组作历史对照。
- 论文聚类、折外比较、置换、自举和散点错位固定种子 20261210。Ward、K-means++、PCA、Phi、有同分的 AUC 均由 NumPy 实现。精确方法、各图分母与缺测界见报告。
- `checks.json` 记录输入路径、有效篇与槽位、案例数、图表清单和输入指纹。两份评审流只对入选并核实的 594 条关联记录计算联合指纹。手工核对过的个案解释和报告文字绑定本次回执版本。
- `test_eda.py` 覆盖先过滤再解析、路径边界、相同分数、含端点的拥挤带、PCA 常数列、聚类、缺测 AUC 界、转移次数守恒及真实回执配对。

## 离线浏览器验收

`verify_browser.cjs` 只使用已安装的 Playwright 和 Chromium。它将单个 HTML 复制到临时目录，使用独立的无界面浏览器、断网的 context 验证 15 幅图均可显示、文字没有越界、多条件筛选与散点联动、图表缩放、案例展开和手机布局。退出时关闭本次浏览器并清理临时副本。

若 Node 已能解析 Playwright 且它的浏览器已安装，可直接运行以下命令。

~~~sh
node evaluation/eda_report/verify_browser.cjs
~~~

本机也可直接指定已缓存的模块与浏览器，无需下载。

~~~sh
NODE_PATH="/path/to/node_modules" \
EDA_CHROMIUM_PATH="/path/to/chrome-headless-shell" \
node evaluation/eda_report/verify_browser.cjs
~~~

## 文件

| 文件 | 用途 |
| --- | --- |
| `data.py`、`guard.py` | 限定输入、白名单过滤和原答关联 |
| `stats.py`、`analysis.py` | 数值方法、样本定义、选簇、校准、重测和错例选择 |
| `svg.py`、`figures.py` | 中文矢量图、点位和图注 |
| `sections.py`、`cases.py` | 统计表、解读、逐篇人类原句与回执保留意见 |
| `document.py`、`__main__.py` | 生成两种报告并验收输出 |
