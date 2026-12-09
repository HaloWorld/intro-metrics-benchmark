# Publication Review

用一篇论文生成投稿前改稿报告。工具从引言原文给出四项分数、各项保留意见和改写建议。选择全文模式，还会对照引言承诺列出可回查的正文风险。报告包含可离线打开的 HTML、Markdown 和适合集成的 JSON。

## 安装和第一次使用

需要 Python 3.10 或更高版本。本仓库为私有仓库。已有访问权限的用户可以登录 GitHub 下载 wheel，或用已登录的 GitHub CLI 执行下列命令。拿到 wheel 后即可直接安装。源码检出也支持 `python -m pip install .`。[V1.0 发布下载](https://github.com/HaloWorld/intro-metrics-benchmark/releases/tag/v1.0.0)

```sh
gh release download v1.0.0 --repo HaloWorld/intro-metrics-benchmark --pattern publication_review-1.0.0-py3-none-any.whl
python -m pip install ./publication_review-1.0.0-py3-none-any.whl
publication-review --version
```

在运行目录的 `.env` 中填写 `OPENAI_API_KEY=你的密钥`，或通过环境变量提供密钥。环境变量优先。新稿默认使用 OpenAI 的同步接口，按实际用量计费。输入文件、缓存和输出目录均可在仓库之外。

```sh
publication-review paper.pdf
publication-review paper.pdf --mode full --out my-review
publication-review arXiv:1706.03762v7 --out arxiv-review
publication-review 'https://openreview.net/forum?id=Bkg6RiCqY7' --out openreview-review
```

打开输出目录中的 `report.html`。默认目录为当前目录的 `publication-review-report/`。可以点开引文、切换对照组，或展开评分标准。[36 秒报告演示](https://github.com/user-attachments/assets/03619e20-3e0e-4500-9abd-d469bc378023)

| 离线样板 | 引言分 | 文件 |
|---|---:|---|
| 低秩学习 | 6.5 / 16 | [HTML](examples/publication_review/cebdba6c/report.html) · [Markdown](examples/publication_review/cebdba6c/report.md) |
| 局部贝叶斯优化 | 8.5 / 16 | [HTML](examples/publication_review/6739e450/report.html) · [Markdown](examples/publication_review/6739e450/report.md) |
| 理论下界 | 10.5 / 16 | [HTML](examples/publication_review/6a0e7009/report.html) · [Markdown](examples/publication_review/6a0e7009/report.md) |

在 GitHub 上下载 HTML 后即可本地浏览。

## 准备稿件

- **PDF 和论文链接**　支持含文本层的本地 PDF、arXiv 的新旧编号和版本号、OpenReview 的 forum/pdf 链接与 `openreview:ID`、HTTP(S) 文档直链。使用公开可下载的文档。在要求登录或人工验证的网络中，OpenReview 可能返回 403，请用浏览器下载自己有权访问的 PDF，然后传本地路径。
- **文本和 JSON**　纯文本可只写引言。全文 Markdown 用章节标题标出 Introduction / 引言、方法、结果或证明、讨论或结论。JSON 使用下方 Python 示例中的同名字段。
- **提取边界**　PDF 需要能辨认引言及其后的章节。扫描件请先做 OCR；复杂分栏、公式和表格应对照原稿核实，必要时改传已校对的 Markdown 或 JSON。正文读者使用提供的文本，嵌入图像和外部附件需要作者另行核查。单份文档上限 48 MiB，PDF 上限 300 页。

默认作者自查会在本机排除首页、文献表和致谢段，处理可识别的邮箱、项目链接、已知身份和页眉脚注，再把编号文字交给读者。复杂排版和叙述中的隐含自引仍可能透露身份。对匿名性要求高时，请先检查稿件，并用 `--anonymity strict` 启用原稿身份检查。JSON 还可提供 `front`、`known_identities` 和 `own_urls` 作为本地筛查线索。

## 同步、Batch 和离线复用

```sh
publication-review paper.pdf --mode full --transport batch --out batch-review
publication-review paper.pdf --mode full --offline --out offline-copy
```

同步和 Batch 使用同一模型 `gpt-6.2-sol`、medium 推理强度及冻结量表。Batch 单价较低，命令会等待回执。相同读稿请求复用缓存；更换正文只重做受影响的请求。默认按操作系统存入用户缓存目录，可用 `--cache` 或 `PUBLICATION_REVIEW_CACHE` 指定位置。缓存可能包含原始下载和读稿回执，请保存在自己的用户目录。离线模式只读取本地稿件、已缓存的下载和回执。

退出码 `0` 表示所选模块均已完成。`1` 表示已保存报告，至少一项因材料、身份、引用或服务问题而缺测。`2` 表示输入、下载或输出失败。缺测原因见终端和报告。只有 `intro.total` 用于排序。正文风险与缺测不会改变它。

## Python API

```python
from publication_review import review, save

report = review("paper.pdf", mode="full")
save(report, "my-review")
print(report["intro"]["total"])  # 缺测为 None

# 也可用文本或结构化稿件接入现有流水线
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

`review()` 接收路径、链接、ID、引言文字或稿件字典。可选的 `paper_type` 为 `method`、`theory`、`resource`、`empirical` 或 `unknown`。用 `validate(report)` 校验结果，或从 `publication_review` 导入 `SCHEMA_PATH` 取得随包安装的 JSON Schema。每条引用都须在对应稿件视图中逐字唯一定位，核验失败时相应模块标为 `withheld`。[报告契约](publication_review/standards/v1/report.schema.json)

## 标准与来源

四项各按 0–4 半分计，引言总分最高 16。对照线来自实测论文，不能由分位读出个人录用概率。[量表及实证边界](docs/evidence.md) · [冻结资产清单](publication_review/standards/v1/manifest.json)

持续评测、参考线复算和 ICLR 2027 前 512 位封存的核验入口均在评测区。清理前的完整仓库由固定提交保留。[持续评测](evaluation/README.md) · [完整历史归档](https://github.com/HaloWorld/intro-metrics-benchmark/tree/b81ac28c4f40f3ee981146215a6865e8e6483604)
