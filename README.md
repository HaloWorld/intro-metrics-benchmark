# Publication Review

Publication Review 是 `intro-metrics-benchmark` 从论文评测中做出的投稿前自查工具。给它一篇论文，就能看到引言哪项需要重写、正文哪项承诺需要补证据，以及判断依据的原句。

**[▶ 36 秒报告演示 · 点开引文、切换参考组、展开量表](https://github.com/user-attachments/assets/03619e20-3e0e-4500-9abd-d469bc378023)**

- **引言评四项**　相对最接近前作的推进、机制为何解决限制、核心主张与证据的匹配、问题分量与推进杠杆。v1.2.0 用冻结 V1 量表独立评 4 轮。单轮每项 0–4 分，步长 0.5。至少 3 轮有效才取均值，少于 3 轮标记缺测。引言总分满分 16。
- **正文查四轴**　跨设置与消融、推导与设计严谨性、基线公平性与隐性代价、证据与承诺匹配度。正文风险和缺测均不扣引言分。

**用它做引言写作结构自查，找改稿线索。** 200 篇独立留出初稿的两组复评中，单篇总分的 95% 误差半宽从单轮 1.09 分降到四轮均分 0.47 分，两组相差至少 1 分的比例从 26.2% 降到 1.7%。约半数稿件仍有至少一项触发边界提示，按低于 2 分的项数划分的三档补稿建议仍有 14.2% 翻转。请结合原句判断要补什么。

留出集同届录用与拒稿排对率为 64.4%，高于随机。Oral 与 Poster 排对率为 43.0%，未能区分两档。与人类早期审稿均分的届内相关为 −0.011。只读引言无法核查正文实验强度、推导假设与外部新颖性，不能据此预测录用或替代全文评审。[实证与适用边界](docs/evidence.md)

## 安装和第一次使用

需要 Python 3.10 或更高版本，以及**有权调用 `gpt-6.2-sol` 的 `OPENAI_API_KEY`**。在运行目录的 `.env` 中填写 `OPENAI_API_KEY=你的密钥`，或设置同名环境变量，环境变量优先。浏览离线样板无需密钥。

本仓库为私有仓库。下载 v1.2.0 的 wheel 后，可在下载目录运行 `python -m pip install publication_review-1.2.0-py3-none-any.whl`。如从源码安装，请在仓库根目录运行下方命令。[v1.2.0 发布说明与下载](https://github.com/HaloWorld/intro-metrics-benchmark/releases/tag/v1.2.0)

```sh
python -m pip install .
publication-review --version
```

命令行默认评引言并检查正文。只评引言时加 `--intro-only`。交互终端用青色动画显示当前步骤。每个结束的步骤保留一行，绿色 ✓ 表示完成，黄色 ! 表示缺测或中断，红色 × 表示失败。每行显示该步骤的耗时。设置 `NO_COLOR=1` 可关闭颜色。重定向标准错误时，每个步骤单独占一行，标准输出仍只给出 HTML 报告路径。

```sh
publication-review paper.pdf
publication-review paper.pdf -o my-review
publication-review intro.txt --intro-only
publication-review arXiv:1706.03762v7
publication-review 'https://openreview.net/forum?id=Bkg6RiCqY7' --out openreview-review
```

### CLI 参数速查

| 参数 | 默认值 | 作用 |
|---|---|---|
| `manuscript` | 必填 | 一篇稿件的路径、链接、ID 或引言文字。 |
| `--intro-only` | 关闭 | 只评引言，跳过正文检查。 |
| `-q`、`--quiet` | 关闭 | 隐藏进度，仍输出报告路径、缺测原因和错误。 |
| `-o OUT`、`--out OUT` | `publication-review-report` | 将三个报告文件写入指定目录。 |
| `--version` | — | 显示工具版本后退出。 |
| `-h`、`--help` | — | 显示帮助后退出。 |

下载的稿件和读稿回执默认存入系统用户缓存目录，可通过 `PUBLICATION_REVIEW_CACHE` 指定其他目录。旧版的单轮回执可作第 1 轮，新版只补缺少的轮次。四份回执齐备后，可离线复现均分和原句。重新独立评阅同一引言仍可能得到不同分数。

### 阅读与保存报告

| 输出文件 | 适用场景 |
|---|---|
| `report.html` | 本地离线交互阅读，可点开原句、切换参考组或展开量表。 |
| `report.md` | 在编辑器中对照修改，把建议发给合作者或存入版本库。 |
| `report.json` | 接入脚本，读取分数、正文风险、引文位置和费用回执。 |

JSON 顶层有六个必填字段。`schema_version` 标记契约版本，`mode` 记录本次模式，`source_id` 标识编号后的引言。`intro` 含四项及总分（缺测时 `total` 为 `null`），`body` 含正文发现及状态（`ready`、`withheld` 或 `not_requested`），`quality` 记录输入筛查、引文核验和计费。1.1.0 生成的报告另有日期 `generated_at`，文字引文可带最多 400 字的上下文。旧版报告仍可直接打开和渲染。[完整 JSON 样板](examples/publication_review/6a0e7009/report.json) · [报告 Schema](publication_review/standards/v1/report.schema.json)

在 v1.2.0 中，`intro.aggregation` 记录四轮的有效数、各轮总分和代表轮。报告选取四维得分最接近均值的一轮展示主张、原句和改写建议。某项在有效轮之间跨过 2 分线（既有低于 2 分也有至少 2 分），或最高与最低相差至少 1 分时，报告会列出各轮分数供作者复核。下方三个离线样板来自早期单轮报告。

每轮选句都须在编号文本中逐字唯一定位。整段引言选句可以包含 `[URL]` 或 `[redacted]`，删去标记后仍须有实质文字。提取承诺、核查正文所用的自由短引及其扩展必须避开脱敏标记。审计中可逐轮核对定位次数和失败原因。

退出码 `0` 表示所选模块均已完成，`1` 表示报告已保存但有模块缺测，`2` 表示输入、下载或输出失败。缺测原因见终端和报告。

引言长句按词数切分时，若切出的句尾在文中重复，工具会把它并回前一段。已有评审同时选中这两段时，重跑即可从缓存恢复连续原句。如果只选中重复片段，仍会报告缺测。

正文短引在指定段落只出现一次、但其他段落也用了同样措辞时，工具会在本次运行中补入同段的连续原文，再核验整条引文是否唯一。这一步在本机完成，不新增模型费用。报告的技术审计会记下原短引和重复段落。

仍有引文核验失败时，终端和报告会逐条显示短引、段落编号和失败原因，包括指定段落没有逐字匹配、同一段存在多个落点或不同段落的上下文仍然相同。原段有可供重选的片段时，重跑同一条全文命令可复用原评审，最多新增一次引文重选请求。段落缺失、读者弃选或仍无法核验时，正文保留缺测。

| 离线样板 | 引言分 | 文件（HTML 下载后本地打开） |
|---|---:|---|
| 低秩学习 | 6.5 / 16 | [HTML](examples/publication_review/cebdba6c/report.html) · [Markdown](examples/publication_review/cebdba6c/report.md) |
| 局部贝叶斯优化 | 8.5 / 16 | [HTML](examples/publication_review/6739e450/report.html) · [Markdown](examples/publication_review/6739e450/report.md) |
| 理论下界 | 10.5 / 16 | [HTML](examples/publication_review/6a0e7009/report.html) · [Markdown](examples/publication_review/6a0e7009/report.md) |

## 准备稿件

- **PDF 和论文链接**　支持含文本层的本地 PDF、arXiv 的新旧编号和版本号、OpenReview 的 forum/pdf 链接与 `openreview:ID`、HTTP(S) 文档直链。OpenReview 在需要登录或人工验证的网络可能返回 403，此时请用浏览器下载有权访问的 PDF，再传本地路径。
- **本地 LaTeX**　v1.2.0 的 wheel 和源码版都支持直接运行 `publication-review main.tex`，或在 Python 中调用 `review("main.tex", mode="full")`。使用 UTF-8 源稿，通过 `\section{Introduction}` 或 `\section{引言}` 标出引言。拆分工程只需传主文件，工具按顺序读取工程内 `\input` 和 `\include` 指向的 `.tex` 章节，无需安装 TeX 编译器。
- **文本和 JSON**　只有引言的纯文本无需标题，运行 `publication-review intro.txt --intro-only` 即可。全文 Markdown 用标题标出 Introduction / 引言及各正文章节。理论稿可保留自己的章节名，正文须有可辨认的结果陈述、证明过程和收尾。JSON 使用下方 Python 示例中的字段。
- **提取与匿名**　PDF 需能定位引言和下一节。扫描件请先做 OCR。复杂分栏、公式、表格、嵌入图像和附件应对照原稿核实，必要时改传校对过的 Markdown 或 JSON。单份文档上限 48 MiB，PDF 上限 300 页。作者模式会排除首页、致谢和文献表，处理可识别的邮箱、项目链接和已知身份。隐含自引仍可能透露身份。可用 JSON 的 `front`、`known_identities` 和 `own_urls` 提供筛查线索。

LaTeX 的相对路径优先从主文件目录解析，其次从引用它的文件目录解析。缺失章节、循环引用和指向工程外的路径会报错。展开总量上限为 48 MiB、256 次文件读取、32 层包含。引文定位在提取、去敏后的编号文本中，数学公式保留 TeX 写法。依赖自定义宏、条件编译生成正文或图片才能读懂的稿件，建议提交编译好的 PDF。

## 单篇全文要多久、花多少

两种通道均使用 `gpt-6.2-sol` 和 medium 推理强度。首次全文评审最多 **6 个请求**。默认同步通道并行发出 4 个引言请求，同时提取引言承诺，核验承诺后开始核查正文。耗时取决于两路中较慢的一路。Batch 将未缓存的引言轮次合在同一批；全文另需提取承诺和核查正文两个批次。只评引言可加 `--intro-only`。

在 200 篇留出集上，**四轮引言**的 Batch 实测平均费用约为 **US$0.037/篇**，按相同用量折算同步约为 **US$0.074/篇**。全文另计提取承诺和正文核查的实际用量。缓存齐备时可离线重放，另行请求正文引文重选时会单列费用。篇幅、输出长度和排队时间影响每篇的费用和耗时。缓存可能包含原始下载和回执，请保存在自己的用户目录。[模型计价](https://developers.openai.com/api/docs/models/gpt-6.2-sol) · [Batch 处理窗口](https://platform.openai.com/docs/guides/batch)

## Python API

`review()` 默认只评引言（`mode="intro"`）。可用 `mode="full"` 开启正文检查，用 `anonymity="strict"` 启用严格双盲筛查，用 `transport="batch"` 提交批处理。离线复用本地稿件或已缓存的下载与回执时传 `offline=True`，单次调用的缓存目录可用 `cache` 指定。

```python
from publication_review import review, save

report = review("paper.pdf", mode="full")
save(report, "my-review")
print(report["intro"]["total"])  # 缺测为 None

# 已有结构化稿件时，直接传入字典
report = review(
    {
        "introduction": intro_text,
        "paper_type": "empirical",
        "body": [
            {"section": "Methods", "text": method_text},
            {"section": "Results", "text": result_text},
            {"section": "Discussion", "text": discussion_text},
        ],
    },
    mode="full",
    anonymity="strict",
    transport="batch",
)
```

`review()` 接收路径、链接、ID、引言文字或稿件字典。可选的 `paper_type` 为 `method`、`theory`、`resource`、`empirical` 或 `unknown`。从 `publication_review` 导入 `validate` 即可校验报告，`SCHEMA_PATH` 指向随包安装的 Schema。

## 仓库地图

| 入口 | 用途 |
|---|---|
| [`publication_review/`](publication_review/) | 可独立安装的 CLI 和 Python 工具。使用随包发布的冻结标准资产。[V1 量表、参考线与契约](publication_review/standards/v1/manifest.json)。 |
| [`evaluation/`](evaluation/README.md) | 持续评测区，维护 Benchmark V1、参考线标定和 ICLR 2027 前 512 位封存预测的放榜后核验。 |
| [`archive/pre-v1-research`](https://github.com/HaloWorld/intro-metrics-benchmark/tree/b81ac28c4f40f3ee981146215a6865e8e6483604) | 指向清理前完整仓库及其提交历史的 Git 标签。 |
