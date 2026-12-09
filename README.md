# Publication Review

Publication Review 是 `intro-metrics-benchmark` 从论文评测中做出的投稿前自查工具。给它一篇论文，就能看到引言哪项需要重写、正文哪项承诺需要补证据，以及判断依据的原句。

**[▶ 36 秒报告演示 · 点开引文、切换参考组、展开量表](https://github.com/user-attachments/assets/03619e20-3e0e-4500-9abd-d469bc378023)**

- **引言评四项**　相对最接近前作的推进、机制为何解决限制、核心主张与证据的匹配、问题分量与推进杠杆。每项 0–4 分，步长 0.5。唯一排序分 `intro.total` 最高 16 分。
- **正文查四轴**　跨设置与消融、推导与设计严谨性、基线公平性与隐性代价、证据与承诺匹配度。正文风险和缺测均不扣引言分。

与让模型直接通读 PDF 给总评相比，这份报告的每条引文都要在去敏、编号后的稿件中逐字唯一定位。定位失败，对应模块标为缺测。报告内置顶会录用稿、拒稿及 CCF A / B / C / 目录外论文的实测参考线。在 111 篇共同有效历史稿的 420 对同届录用与拒稿比较中，四项引言分排对 72.3%，同模型直接读全文为 71.2%。这组数字描述历史样本，单篇稿件的录用概率仍未知。[实证与适用边界](docs/evidence.md)

## 安装和第一次使用

需要 Python 3.10 或更高版本，以及**有权调用 `gpt-6.2-sol` 的 `OPENAI_API_KEY`**。在运行目录的 `.env` 中填写 `OPENAI_API_KEY=你的密钥`，或设置同名环境变量，环境变量优先。浏览离线样板无需密钥。

本仓库为私有仓库。有访问权限的用户可以下载已发布的 wheel，也可以在源码检出中运行 `python -m pip install .`。以下命令用已登录的 GitHub CLI 安装当前发布版。[V1.0.1 下载页](https://github.com/HaloWorld/intro-metrics-benchmark/releases/tag/v1.0.1)

```sh
gh release download v1.0.1 --repo HaloWorld/intro-metrics-benchmark --pattern publication_review-1.0.1-py3-none-any.whl
python -m pip install ./publication_review-1.0.1-py3-none-any.whl
publication-review --version
```

**传入完整 PDF、LaTeX 稿件或论文链接时，默认仍是 `--mode intro`，只评引言。要核查正文，请显式加 `--mode full`。**

```sh
publication-review paper.pdf
publication-review paper.pdf --mode full --out my-review
publication-review arXiv:1706.03762v7 --mode full
publication-review 'https://openreview.net/forum?id=Bkg6RiCqY7' --out openreview-review
```

### CLI 参数速查

| 参数 | 默认值 | 作用 |
|---|---|---|
| `manuscript` 或 `--input 稿件` | 必填其一 | 一篇稿件的路径、链接、ID 或引言文字。`--input` 是兼容写法。 |
| `--mode {intro,full}` | **`intro`** | `intro` 只评引言，`full` 增查正文四轴。 |
| `--anonymity {author,strict}` | `author` | 作者自查先在本机去敏。严格双盲模式在原稿中筛查身份线索，命中时拦截相应模块。 |
| `--transport {sync,batch}` | `sync` | 同步等候单篇结果，或提交低单价 Batch 并等待完成。 |
| `--out 目录` | `./publication-review-report/` | 写入本次报告的三个文件。 |
| `--cache 目录` | `PUBLICATION_REVIEW_CACHE`，未设时用系统用户缓存目录 | 指定下载和读稿回执的缓存位置。 |
| `--offline` | 关闭 | 只用本地稿件、已缓存的下载和回执。 |
| `--version` | 关闭 | 显示工具版本后退出。 |
| `-h`、`--help` | 关闭 | 显示帮助后退出。 |

### 阅读与保存报告

| 输出文件 | 适用场景 |
|---|---|
| `report.html` | 本地离线交互阅读，可点开原句、切换参考组或展开量表。 |
| `report.md` | 在编辑器中对照修改，把建议发给合作者或存入版本库。 |
| `report.json` | 接入脚本，读取分数、正文风险、引文位置和费用回执。 |

JSON 顶层有六个字段。`schema_version` 标记契约版本，`mode` 记录本次模式，`source_id` 标识编号后的引言。`intro` 含四项及总分（缺测时 `total` 为 `null`），`body` 含正文发现及状态（`ready`、`withheld` 或 `not_requested`），`quality` 记录输入筛查、引文核验和计费。[完整 JSON 样板](examples/publication_review/6a0e7009/report.json) · [报告 Schema](publication_review/standards/v1/report.schema.json)

退出码 `0` 表示所选模块均已完成，`1` 表示报告已保存但有模块缺测，`2` 表示输入、下载或输出失败。缺测原因见终端和报告。

若正文因短引无法逐字唯一定位而缺测，保留原稿与缓存，**重跑同一条全文命令**即可。工具复用原评审，只把失败引用的疑点和原编号块内的候选片段交给读者重选，最多新增一次请求。重选结果也会缓存。读者弃选或仍无法核验时，正文继续缺测，引言分保持原值。

| 离线样板 | 引言分 | 文件（HTML 下载后本地打开） |
|---|---:|---|
| 低秩学习 | 6.5 / 16 | [HTML](examples/publication_review/cebdba6c/report.html) · [Markdown](examples/publication_review/cebdba6c/report.md) |
| 局部贝叶斯优化 | 8.5 / 16 | [HTML](examples/publication_review/6739e450/report.html) · [Markdown](examples/publication_review/6739e450/report.md) |
| 理论下界 | 10.5 / 16 | [HTML](examples/publication_review/6a0e7009/report.html) · [Markdown](examples/publication_review/6a0e7009/report.md) |

## 准备稿件

- **PDF 和论文链接**　支持含文本层的本地 PDF、arXiv 的新旧编号和版本号、OpenReview 的 forum/pdf 链接与 `openreview:ID`、HTTP(S) 文档直链。OpenReview 在需要登录或人工验证的网络可能返回 403，此时请用浏览器下载有权访问的 PDF，再传本地路径。
- **本地 LaTeX**　从当前源码安装后，可运行 `publication-review main.tex --mode full`，或在 Python 中调用 `review("main.tex", mode="full")`。此入口晚于已发布的 v1.0.1 wheel。使用 UTF-8 源稿，通过 `\section{Introduction}` 或 `\section{引言}` 标出引言。拆分工程只需传主文件，工具按顺序读取工程内 `\input` 和 `\include` 指向的 `.tex` 章节，无需安装 TeX 编译器。
- **文本和 JSON**　纯文本可只写引言。全文 Markdown 用标题标出 Introduction / 引言及各正文章节。理论稿可保留自己的章节名，正文须有可辨认的结果陈述、证明过程和收尾。JSON 使用下方 Python 示例中的字段。
- **提取与匿名**　PDF 需能定位引言和下一节。扫描件请先做 OCR。复杂分栏、公式、表格、嵌入图像和附件应对照原稿核实，必要时改传校对过的 Markdown 或 JSON。单份文档上限 48 MiB，PDF 上限 300 页。作者模式会排除首页、致谢和文献表，处理可识别的邮箱、项目链接和已知身份。隐含自引仍可能透露身份。可用 JSON 的 `front`、`known_identities` 和 `own_urls` 提供筛查线索。

LaTeX 的相对路径优先从主文件目录解析，其次从引用它的文件目录解析。缺失章节、循环引用和指向工程外的路径会报错。展开总量上限为 48 MiB、256 次文件读取、32 层包含。引文定位在提取、去敏后的编号文本中，数学公式保留 TeX 写法。依赖自定义宏、条件编译生成正文或图片才能读懂的稿件，建议提交编译好的 PDF。

## 单篇全文要多久、花多少

同步与 Batch 都使用 `gpt-6.2-sol`、medium 推理强度及同一量表。一次新的全文诊断依次评引言、提取承诺、核对正文。下表为美元，费用按回执用量折算。

| 通道 | 已观察到的耗时 | 单篇全文参考费用 |
|---|---|---|
| 同步（默认） | 一篇短测试稿的三个请求共约 85 秒，从首次请求到最后回执。 | 该稿约 **$0.0413**。 |
| Batch | 三份历史样板所在的共享批次，每批约 3–12 分钟。这些样板没有可比的单篇端到端计时。 | 三份样板实际用量约 **$0.038–0.131/篇**。按上行短稿的相同用量估算，Batch 约 **$0.0206**。 |

篇幅、输出长度和排队时间都会影响结果。Batch 按标准同步单价的 50% 计价，每个批次的处理窗口为 24 小时。全文涉及先后提交的三个批次。完全命中缓存时无需新增模型调用。缓存可能含原始下载和回执，请保存在自己的用户目录。[模型计价](https://developers.openai.com/api/docs/models/gpt-6.2-sol) · [Batch 处理窗口](https://platform.openai.com/docs/guides/batch)

## Python API

```python
from publication_review import review, save

report = review("paper.pdf", mode="full")
save(report, "my-review")
print(report["intro"]["total"])  # 缺测为 None

# 已有结构化稿件时，直接传入字典
report = review({
    "introduction": intro_text,
    "paper_type": "empirical",
    "body": [
        {"section": "Methods", "text": method_text},
        {"section": "Results", "text": result_text},
        {"section": "Discussion", "text": discussion_text},
    ],
}, mode="full", anonymity="strict", transport="batch")
```

`review()` 接收路径、链接、ID、引言文字或稿件字典。可选的 `paper_type` 为 `method`、`theory`、`resource`、`empirical` 或 `unknown`。从 `publication_review` 导入 `validate` 即可校验报告，`SCHEMA_PATH` 指向随包安装的 Schema。

## 仓库地图

| 入口 | 用途 |
|---|---|
| [`publication_review/`](publication_review/) | 可独立安装的 CLI 和 Python 工具。使用随包发布的冻结标准资产。[V1 量表、参考线与契约](publication_review/standards/v1/manifest.json)。 |
| [`evaluation/`](evaluation/README.md) | 持续评测区，维护 Benchmark V1、参考线标定和 ICLR 2027 前 512 位封存预测的放榜后核验。 |
| [`archive/pre-v1-research`](https://github.com/HaloWorld/intro-metrics-benchmark/tree/b81ac28c4f40f3ee981146215a6865e8e6483604) | 指向清理前完整仓库及其提交历史的 Git 标签。 |
