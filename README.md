# 论文引言指标筛选 benchmark

目标是筛出少量值得接入 Publication System 的作者提示。每条提示要能落到真实引言的原句，并且留下它会误导作者的例子。本仓库独立运行。继续工作时先读 [STATUS.md](STATUS.md)，再打开相应轮次的预期和反例。

## Publication System 作者工具

编号 V1 只读引言，四项各 0–4 分，按半分相加得到唯一排序分 `intro.total`。全文模式另外给作者四项正文风险清单。正文质疑、缺补充材料、引用失效都不改写引言分。[架构决策与反例](docs/SYSTEM_ARCHITECTURE.md) · [稳定 JSON Schema v1.0.0](schema/publication-review-v1.schema.json)

在仓库根目录用 Python 3.12 和项目依赖 `jsonschema` 运行。新稿默认使用根目录 `.env` 内的 `OPENAI_API_KEY`，模型为 `gpt-6.2-sol`、medium，仅走 OpenAI Batch。命令等待回执，重复运行复用本地缓存。每次把 `report.json`、`report.md`、可离线打开的 `report.html` 写到指定目录。

```sh
python -m publication_review --mode intro --input intro.txt --out out/intro
python -m publication_review --mode full --input paper.md --out out/full
python -m publication_review --mode full --input paper.md --offline --out out/replay
```

`intro.txt` 只放匿名引言；全文 Markdown 用同级标题标出引言、方法或理论、结果或证明、结论或讨论，保留随文附录和可读表格。也可传 UTF-8 JSON。以下是 Python 接口的输入形式，各段请用完整原稿文字替换。

```python
from publication_review import review
from publication_review.render import save

paper = {
    "introduction": intro_text,
    "paper_type": "resource",
    "body": [
        {"section": "Methods", "text": method_text},
        {"section": "Results", "text": results_table_and_caption},
        {"section": "Conclusion", "text": conclusion_text},
    ],
}
report = review(paper, mode="full")
save(report, "out/full")
```

`paper_type` 可省略，由引言读者判断；可选 `method / theory / resource / empirical / unknown`。可另给 `front`（首页文字）、`known_identities`（本稿作者和单位的字符串列表）及 `own_urls`（自有项目地址列表）做本地匿名检查。后两项不送模型。现版本接收可读文本和文本表格，图像型 PDF 须先转为可读稿件。三份历史样板中保留了经原图核查的图号。正文、附录与引言均采用稿内稳定编号，质检给出引文位置和来源指纹。

新稿的 `source_id` 取自脱敏后的编号引言，同一引言可在两种模式之间关联。正文修改由正文请求指纹区分。历史样板沿用归档盲号。

`--offline` 禁用联网，缺少已有回执会标记缺测。命令退出码 0 表示所选模块均产出，1 表示已保存含缺测说明的报告，2 表示输入或归档错误。`--cache` 或 `PUBLICATION_REVIEW_CACHE` 可指定 API 回执目录。

[观看 36 秒作者改稿报告演示](https://github.com/user-attachments/assets/03619e20-3e0e-4500-9abd-d469bc378023)（低秩学习样例）

| 离线作者样板 | 引言分 | 打开报告 |
|---|---:|---|
| 低秩学习 `cebdba6c` | 6.5 / 16 | [Markdown](examples/publication_review/cebdba6c/report.md) · [HTML](examples/publication_review/cebdba6c/report.html) |
| 局部贝叶斯优化 `6739e450` | 8.5 / 16 | [Markdown](examples/publication_review/6739e450/report.md) · [HTML](examples/publication_review/6739e450/report.html) |
| 理论下界 `6a0e7009` | 10.5 / 16 | [Markdown](examples/publication_review/6a0e7009/report.md) · [HTML](examples/publication_review/6a0e7009/report.html) |

HTML 自带图表、样式和交互。可多选雷达图对照线，点开评分标准、分档依据或正文引文。默认显示 254 篇顶会录用稿与 78 篇拒稿的均值；录用稿总分第 90 百分位是 9.5/16。首屏显示严格低于本稿的比例，同分另列。

CCF 开发集各档送评 30 篇，A、B、C、目录外分别有 27、29、29、28 篇有效。120 次 Batch 回执合计 $0.93158255。参考配置保存四维均值、总分直方图、分位与来源，附带独立复算所需的输入和回执指纹。未来新增实测参考线，在 `profiles` 列表追加相同格式的一条记录即可。维度顺序是前作推进、作用机制、证据匹配、问题分量。[实测参考配置](publication_review/reference_profiles.json) · [离线复算脚本](scripts/publication_reference_study.py)

只带本仓库也能重绘三份样板。下列命令只读取选定样板已保存的核验结果，本次新增费用为零。

```sh
python -m publication_review --mode full --sample 6a0e7009 --offline --out out/theory
python -m pytest -q tests/test_publication_review.py
```

持有本地研究原件时，可另加 `--source-cache /path/to/local --archive-root /path/to/reports/reviewer_criteria`，从该篇的归档答卷、正文与图块重新核验。原件重放由 `PUBLICATION_SOURCE_CACHE` 与 `PUBLICATION_ARCHIVE_ROOT` 两个环境变量或这两个命令参数指定。

## 同届论文分档回测

**Benchmark V1** 固定了三条对照线，同届异档论文两两比较，同分记半。在 ICLR 2026 同一批 252 篇上，匿名引言黑盒直读排对 66.0%，四项结构化量表排对 60.8%，人类早期评审均分排对 82.3%。NeurIPS 2021 提供跨会议验证。ICLR 2027 的放榜前预测覆盖固定名单前 512 位。[V1 主报告](reports/reviewer_criteria/formal/report.md) · [2027 封存清单与两份回执](reports/reviewer_criteria/formal/iclr-2027/v1-512/report.md) · [离线复算](reports/reviewer_criteria/formal/reproduce.md)

[打开中文离线报告与本地算分器](reports/peer_tier_benchmark/report.html)。回测衡量分数把同届高档稿排在低档稿前面的概率。ICLR 2026 的真实早期评审在 5,351 篇上排对 83.6%。在独立扩样的 262 篇有效稿上，匿名引言贡献分排对 66.6%，同一读者按旧卡打分排对 56.2%。报告列出缺稿的影响、跨届结果和多次筛选的误报率。[逐篇外部结果](reports/peer_tier_benchmark/papers.jsonl) · [复现与提交预测](reports/peer_tier_benchmark/reproduce.md)

## 强模型读稿与 IntroIR 对照实验

[打开可离线阅读的中文报告](reports/introir_vs_llm/report.html)。主实验的 40 篇论文中，直接读稿判对 37 条固定主张，加 IntroIR 判对 36 条。两组的自由审查均有 40 条意见获模型盲核认可。现有融合只在另列的 20 篇旧稿有原模型输出，两次盲核均显示强模型直接读稿交付了更多有效意见。[逐篇数据与复现](reports/introir_vs_llm/reproduce.md)

[打开 40/40 的评测审计](reports/introir_judge_audit/report.html)。这轮给原裁判出了一份有答案的试卷，逐字重评两组旧答，又用新指令实际读稿。报告将事实正确、命中预先登记的问题和经原稿核实的额外发现分别计数。[数据与最短复现命令](reports/introir_judge_audit/reproduce.md)

[打开评测指标诊断](reports/introir_metric_diagnosis/report.html)。这轮对照同一篇论文的两条完整原答，用有独立答案的事实改动、编辑重点变化、同义改写及原样重复，检验三种评法。报告列出逐篇意见和原稿证据。[数据与复现](reports/introir_metric_diagnosis/reproduce.md)

## 多模态引言样板

9 篇引言提供正文、图表、引文、公式、来源位置和句法分析，其中 2 篇可对照同一版本的 LaTeX 与 PDF 结果。逐篇核查和写作提示实验见[试点报告](docs/PILOT.md)。离线验收、从原稿重建及接入新稿见[数据格式与命令](docs/DATA_SCHEMA.md)。

## 固定研发集和测试集

[打开 720 篇会议论文引言数据集](data/benchmark/README.md)。120 篇用于研发，另外 600 篇用于方法冻结后的测试。两组均提供 UTF-8 TXT、论文来源和图表页码。克隆仓库后可直接运行 `python3 scripts/verify_benchmark.py` 校验，无需联网。

## 重跑第一轮

在仓库根目录执行以下命令。当前机器已备齐输入，无需联网。

```sh
python3 run.py
```

脚本从原版 PDF 或同版逐页归档文本重新提取 30 篇引言，逐篇核对来源指纹，运行规则、构造改写和所有已记录的反例。默认与 [已提交的逐篇结果](rounds/01/results.json) 完整比对。出现差异会报错。需要单独保存输出时可用 `python3 run.py --output /tmp/intro-r01.json` 。

依赖为 Python 3.9 或更高版本和 Poppler 的 `pdftotext`。第一轮使用 26.11.0，无第三方 Python 包。程序会在 PATH 和本机 Codex 的运行环境里查找该工具，也接受 `PDFTOTEXT` 指定的可执行文件。不同版本可能改变 PDF 行号，逐篇文本指纹可以发现这种变化。

换机器后，可以复制本仓库的 `local/` 目录，或在联网环境运行 `python3 scripts/fetch_calibration.py` 恢复相同输入。缺源时，相应论文记为 NA。原文缓存不进入 Git。查看一篇引言及位置用 `python3 scripts/read_calibration.py I084`，加 `--cues` 可查看更宽的比较措辞及其邻句，方便找漏报。

## 固定样本

| 历史分组 | 不同论文数 | 第一轮用途 |
|---|---:|---|
| 校准 | 30 | 逐篇提取原稿引言并运行 |
| 历史留出 | 70 | 仅登记身份、版本和边界 |
| 流程开发稿 N01–N08 | 8 | 仅登记原稿／改稿配对 |
| 第一批 N09–N24 | 16 | 仅登记配对 |
| 第二批 R01–R16 | 16 | 仅登记配对 |
| 第三批 F01–F16 | 16 | 仅登记配对 |
| **合计** | **156** | **实际使用 30 篇原稿** |

[样本索引](data/papers.json)沿用审计文件的 ID、组名、原版 PDF 指纹和原有配对。每篇配对稿只占一个论文 ID。原稿与改稿按同一 ID 及 original、edited 两种角色对应。后续仍需取得相应版本的引言才能评测。[材料登记](data/SOURCES.md)记有文件路径、指纹和缺件。

## 每轮怎样接手

1. 在校准稿中找反复出现的实际差别，先记 ID、原句与位置，再选最多三项。用 Rubric 界定读者要分清的事情，用 SIAM 模板提出作者可做的改动。CARS 可作为待检验的方向。
2. 把可计算的定义、预期变化和等价改写写入该轮目录，再看输出。优先使用确定性程序；需识别语义时保存原文位置、标签和关系，由代码计算。分开记录原稿、构造改写、历史真实修订及缺测。
3. 回读命中上下文，用独立于触发词的线索找漏报。将关键误报和漏报保存为可执行的回归样本。每轮留一张卡给每个待决候选，记录淘汰理由，更新 STATUS 并提交。
4. 由项目发起人决定继续方向或换思路。获认可后，先把定义、抽取方法、预期及版本冻结，再用 70 篇历史留出稿和三批共 48 篇的原／改稿复核。按同一 ID 逐对核实实际改了什么、何处变好、持平或退步。看到这些结果后再修改定义，同批后续运行标作历史回归。
5. 被否决的方向保留反例和理由。再次提出时写明哪条新证据回应了原反例。没有可检验的新假设时将停点写入 STATUS。

历史分数、期刊分区、奖项和审稿意见只用于找案例。历史模拟读者答卷保留其原有来源。本轮筛选、复核和回归标签均来自本地原文与本轮 Codex 判读，未使用上述历史分数。
