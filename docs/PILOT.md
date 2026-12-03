# 9 篇引言的原页核查与写作提示实验

9 篇原稿生成了 11 份结果，其中同版 LaTeX 与 PDF 双跑 2 篇。11 份均通过格式、文件指纹和原文位置校验。按原页核查后，9 份 QA 为 `pass`，2 份为 `warn`。从空目录重建后，四张索引及各篇正文、图片、IR 共 120 个文件逐字节一致。[版本索引](../data/corpus/documents.jsonl) · [复跑命令](DATA_SCHEMA.md)

## 各篇核查了什么

以下词数为 `prose_lines.txt` 按空白切分的结果，包括标题和列表项。双跑行按 LaTeX、PDF 的顺序列出。核查项来自对原页或原始 Markdown 的逐篇回读，覆盖已登记的顺序、易混入的内容及关键资产。结论的范围限于这些检查。[核查项](../data/pilot/page-checks.json) · [同版 PDF 裁图坐标](../data/pilot/page-regions.json)

| 原稿 | 路线 | 词数（基线） | QA | 原页证据 |
|---|---|---:|---|---|
| A07-2023 | LaTeX、PDF | 662、662（750） | pass、pass | 表 1 浮到引言第 2 页。两边均接回了被表格和页脚截断的句子。 |
| A01-2025 | LaTeX、PDF | 780、782（919） | pass、warn | 图 1 的两个子图合为一图。引言止于第 2 页，正文引用的表 I 在第 3 页。PDF 路线校正了表格错列，四个行内数学符号只保留为正文字符。 |
| A01-2024 | LaTeX | 562（581） | pass | 5 条贡献按原顺序出现，并保留节号引用及倍数中的乘号。 |
| A01-2023 | PDF | 1253（1272） | pass | 还原双栏正文顺序，剥离了插进引言的 ACM 版权和许可说明。 |
| A08-2025 | PDF | 606（611） | pass | 4 段正文后保留了 4 条按原顺序编号的贡献。 |
| I022 | PDF | 941（927） | pass | 旧工作能保证什么写在关系从句里，能沿原句定位。 |
| I035 | PDF | 1409（1401） | warn | 首页机构和电邮已从跨页首句剥离。第 2 页分式保存了原页图，结构化 LaTeX 留空。 |
| I086 | PDF | 1323（1297） | pass | 同一段内的两处比较和列举具体对手的句子都能定位。 |
| cCFqcrq0d8 | Markdown | 931（987） | pass | 14 个行内公式和 1 条脚注单独保存，保留复合词 `performance-sparsity`。可追到原始审稿意见及其所指原句。 |

### 同版双跑

**A07-2023** 的两条路线逐词比对得到相同的 662 个有序词、26 句和 764 个句法词元。整张表的 7 个表头和 4 行数据逐格相同。正文中可以连续读出 “size of an object at the given location”。[LaTeX 视图](../data/corpus/docs/A07-2023/latex/intro.md) · [PDF 视图](../data/corpus/docs/A07-2023/pdf_layout/intro.md) · [表 1 原页裁图](../data/corpus/docs/A07-2023/pdf_layout/tables/table_1.png)

**A01-2025** 的 PDF 把跨栏的引文列表接回了同一句，并按本版其他页的完整拼写恢复了 `free-viewpoint` 和 `Uni-Render`。两条路线均得到 9 个正文块。句法模型在 LaTeX 视图切出 28 句，在 PDF 视图切出 27 句。有序词序列的匹配率为 0.942，按 `difflib.SequenceMatcher(autojunk=False)` 计算。源码把成组引文保存为 21 个节点，PDF 保存为 45 个。源码中的 3 个乘号和 1 个大于号有数学节点，PDF 只保留了四个符号的文字。[LaTeX 视图](../data/corpus/docs/A01-2025/latex/intro.md) · [PDF 视图](../data/corpus/docs/A01-2025/pdf_layout/intro.md)

单独移除所有人工框再跑这份原 PDF，程序依靠同页的图题、子图标签与 4 个图块合成了完整的图 1，正文中也没有混入图注。提交的样板另保留了对照原页的裁图、4 个原始图块坐标和两条子图说明。这一检查覆盖图和正文，表格的逐列校正仍使用复核过的原页列界。[图 1](../data/corpus/docs/A01-2025/pdf_layout/figures/fig_1.png) · [组件和图注](../data/corpus/docs/A01-2025/pdf_layout/figures/fig_1.json)

表 I 有 7 列、5 行数据。PDF 自动解析把 Mesh 行最后一列的 `[17], [54], [100]` 放进左边一列，只留下 `[113]`。样板按原页读回 `[17], [54], [100], [113]`，保留原单元格、校正值和坐标，QA 继续标记错列。LaTeX 表保留源码的跨行、跨列结构和引用顺序 `[17, 113, 100, 54]`。两者包含相同的四项。[表 I 原页](../data/corpus/docs/A01-2025/pdf_layout/tables/table_I.png) · [PDF 校正记录](../data/corpus/docs/A01-2025/pdf_layout/tables/table_I.json) · [LaTeX 单元格](../data/corpus/docs/A01-2025/latex/tables/table_I.json)

**I035 的公式**含有上下排列的求和与分式。PDF 文本读取顺序不足以恢复算式，直接将它用于数学分析会混淆分子和分母。阅读视图使用原页裁图，公式节点另存原始提取值和位置。[公式原页](../data/corpus/docs/I035/pdf_layout/equations/e3.png) · [公式节点](../data/corpus/docs/I035/pdf_layout/nodes/equations.json)

另用样板外的研发稿 C09-2025 验证了通用 PDF 入口。正文止于第 2 页，第 2 页图 1 和第 4 页图 2 都按实际页码取回。历史稿 I012 验证了同版逐页文本入口，并保留了缺少版面信息的警告。两篇均使用独立输出目录。

## 句法信息能否改善作者提示

两种方法读取同一段干净文本，判断选中的比较是否需要作者补充对手。基线调用第一轮原规则。实验规则可利用依存句法、引文及同段上下文。15 个第一轮例子来自已有的误报、漏报和对照。另从研发集选了 3 个新片段，先记录判断和目标谓词，再运行两种方法。标签均为 Codex 原文回读，本轮没有独立人工评审。[第一轮原句](../rounds/01/regressions.json) · [新增片段及预期](../data/pilot/dev-readings.json) · [逐例输出](../data/pilot/experiment-results.json)

| 与回读判断一致的例数 | 原规则 | 句法规则 |
|---|---:|---:|
| 历史 15 例中有明确判断的 14 例 | 6/14 | 13/14 |
| 已用于修复的研发片段 3 例 | 3/3 | 3/3 |

历史 5 个误报全部消失，原有 4 个有效提示均保留，3 个漏报找回 2 个。I067 写了两项增益，句法规则仍漏掉了含糊的对手。I036 的原始判断为待定，两种方法的输出都保留在逐例结果里，计分分母为 14。

审查前，句法规则在这 3 个研发片段上符合 2 个。A08-2023 的 “full finetuning” 已说清基线，现在能正确免于提示。B08-2024 免于提示的依据也能追到对手描述所附的引文。历史片段 I054 仍应提示，修复后能准确指出泛称 “the top-performing open-source LVLMs”，此前提取的是被度量的分数。3 个研发片段都已参与本轮修复，表中结果可用于检查回归。对未见原稿的效果仍待验证，600 篇继续冻结。

重跑片段实验需要与第一轮相同的校准原文、Poppler 的 `pdftotext` 以及完整 Python 依赖。输入齐备后可逐条比对结果。

```sh
uv run --no-sync python -m pipeline.experiment --output local/experiment.json
diff -u data/pilot/experiment-results.json local/experiment.json
```

原先的 30 篇第一轮回放和 720 篇数据完整性检查可以独立运行。

```sh
python3 run.py
python3 scripts/verify_benchmark.py
uv run --no-sync python -m unittest discover -s tests -v
```
