# 引言数据格式与复跑

每个论文版本有一个 `doc_id`。例子中，`A07-2023` 的同一版原稿分别用 LaTeX 和 PDF 解析，两份结果共用论文身份和版本指纹。克隆后可以直接打开其中的正文、表格和配图。[样板目录](../data/corpus/docs/A07-2023)

## 查看与复跑

校验已提交的 11 份结果只需要 Python 3.12 和锁文件中的基础依赖。安装依赖后，以下检查可离线执行。

```sh
uv sync --locked
uv run --no-sync python -m pipeline.cli verify-corpus
uv run --no-sync python -m pipeline.cli render-md A07-2023 --route pdf_layout
```

从原文件重建需要 macOS 或 Linux、可从 PATH 调用的 `latexml` 和完整 Python 依赖。本次使用 LaTeXML 0.8.8、Docling 2.156.0、spaCy 3.8.18 和官方英语模型 `en_core_web_trf` 3.8.0。`--fetch` 按固定修订号下载 Heron 版面模型和 TableFormer 表格模型，日常运行直接使用本地模型目录。[依赖锁](../uv.lock) · [模型版本](../pipeline/model_assets.py)

```sh
uv sync --locked --all-extras
uv run --no-sync python -m pipeline.cli ingest --group pilot --fetch --corpus local/replay
uv run --no-sync python -m pipeline.cli build-ir --corpus local/replay
uv run --no-sync python -m pipeline.cli verify-corpus --corpus local/replay
diff -qr data/corpus local/replay
```

`--fetch` 可恢复缺少的已登记输入与模型，但出版社或归档服务能否提供相同字节取决于上游。也可以复制已经校验过的 `local/benchmark-pdfs/`、`local/pdfs/`、`local/corpus-sources/` 和 `local/docling-models/`，再去掉 `--fetch`。已有 Docling 权重可用 `--models DIR` 指定，arXiv 源包可用 `--source-cache DIR` 指定。历史原稿如 `I035` 必须取得登记指纹对应的 PDF。Markdown 样板自带已核对的引言节选、原稿行号和全稿指纹。[原稿来源](../data/SOURCES.md) · [Markdown 来源](../data/pilot/markdown-source.json)

## 四张索引

| 文件 | 记录的对象与用途 |
|---|---|
| [works.jsonl](../data/corpus/works.jsonl) | 每篇论文一个 `work_id`，附题名、作者、年份、会议及外部标识。先用 DOI、arXiv、DBLP 等强标识匹配。仅靠题名匹配还需作者和年份一致。遇到冲突会报错。 |
| [documents.jsonl](../data/corpus/documents.jsonl) | 每份原稿或改稿一个 `doc_id`，附 `version_role`、`version_sha256`、可选的 `parent_doc_id` 和解析结果清单。双跑时 `primary_extraction_id` 指向 LaTeX，其他路线保留自己的目录、词数、状态和内容指纹。 |
| [slices.json](../data/corpus/slices.json) | 登记研发 120、冻结测试 600、历史校准 30、历史留出 70、原改配对 56、真实审稿配对 45 及本次 9 篇名单。按需入库后才会出现在版本表中。 |
| [annotations.jsonl](../data/corpus/annotations.jsonl) | 从审稿记录和第一轮回读记录生成。每条意见指向论文版本、解析路线、内容指纹、正文块及块内字符区间，并保留引用原句与来源。样板收录 1 条 OpenReview 审稿意见和 5 条第一轮 Codex 回读。 |

版本角色按来源填写。原件证据不足时记为 `unspecified`，保留更细的原始说明。改稿使用新的 `doc_id`，以 `parent_doc_id` 关联同一篇论文的上一版。已有版本更换原稿字节会报错。

## 一份解析结果

`data/corpus/docs/<doc_id>/<route>/` 是独立可读的目录。原始版面再核对应使用 `manifest.json` 登记的同版来源。

| 文件 | 内容 |
|---|---|
| `manifest.json` | 论文身份、原稿地址、原稿版本与实际输入的指纹、`content.json` 的内容指纹、解析器版本和该次入库的 QA 结果。 |
| `content.json` | 按阅读顺序排列标题、段落、列表和独立公式。块内依次保存文本与引文、公式、交叉引用、脚注或 URL 的原始表面形式，同时登记资产插入位置及已剥离的噪声。 |
| `prose_lines.txt`、`intro.md` | 从块重新生成。一块一行的文本保留正文顺序，Markdown 另展示表格、图片、公式及脚注。 |
| `nodes/` | 引文、公式、交叉引用与脚注明细。LaTeX 可保留数学源码和可取得的参考文献项。PDF 公式无法可靠转写时，可保存原页图和原始读取值。 |
| `tables/`、`figures/`、`equations/` | 表格的行列数据、Markdown、图表页码和裁图。图或表可位于引言之外。已人工定位的区域仅匹配特定 PDF 指纹。发生列位校正时同时保存解析器原值、纸面文字及坐标。 |
| `ir.json` | 从本份正文生成的四层引言分析，记录其所用的 `content_sha256`、解析器和模型版本。 |

块内 `char_span=[start,end]` 采用 Unicode 字符下标，左闭右开，所指文本由块的原始片段拼接得到。PDF 页码从 1 开始，矩形以纸面左上角为原点、单位为点，跨页或跨栏拼接保留多段位置。LaTeX 使用 XML 节点 ID，Markdown 使用原文件行号。资产位置区分源文件中的归属、正文引用，以及排版时浮入引言页的情况。[内容 Schema](../schema/bundle_content.schema.json) · [原页区域记录](../data/pilot/page-regions.json)

## 路线与新输入

1. **LaTeX** 接受原生 `.tex`、源包或已确认修订号的 arXiv 预印本。LaTeXML 展开宏和章节，并读取文献表和交叉引用。arXiv 样板用同版 PDF 核对图表。普通自动入库遇到源码缺失或编译失败时，用同版 PDF 接续并记录原因。复跑固定样板时，缺少约定的 LaTeX 路线会报错。
2. **PDF** 使用 Docling 处理已登记的引言页和图表页。带编号的图表题、邻接图片的子图说明、页脚及作者脚注先与正文分开，再接回跨栏或跨页的同一句。对于含多个面板标记或共用图题的相邻图块，可按同页坐标自动合成一图。跨行复合词有同版完整拼写可查时保留连字符。人工登记的原页区域可进一步核对裁图和 PDF 单元格，LaTeX 单元格始终保留源码顺序。对有引言页外引用的稿件，可登记对应的图表页。
3. **Markdown** 接受编辑器草稿和已核验的历史初稿。按段落合并硬换行，拆出脚注和数学节点，保留合法复合词。对于只剩同版逐页文本的历史稿，另有 `plaintext` 降级路线，记录原页行号和缺失版面的警告。

`ingest --id` 可接受多个登记 ID。`--group` 支持 `pilot`、`dev`、`test`、`historical`、`historical400` 和 `reviewer-grounded`。历史 400 入口需要原始归档，本地登记中 132 篇具备可核验版本，45 篇同时有审稿意见配对。研发清单有 53 篇登记了 arXiv 修订号，测试清单有 536 篇。原稿能否编译还需实际运行。600 篇在本次试点保持冻结。

每篇论文的每条路线先写到临时目录，解析成功后移除旧目录，再把新结果移入原位。如果替换过程被中断，可单独重跑该篇。批次结束时统一刷新索引。如果后续论文解析失败，已完成的结果仍可使用。

新稿用 `ingest --input records.json --corpus local/drafts`，路径相对于 `records.json`。省略 `source_sha256` 时，入库会计算原稿的 SHA-256 并记入 `manifest.json`。填写时，文件指纹须与给定值一致。Markdown 原稿已含全文时，可另填 `heading` 和 `next_heading` 限定引言。PDF 需填 `intro_pages`，并可登记章节边界、`mentions` 和 `caption_pages`。[可运行的草稿例子](../tests/test_bundles.py)

```json
[{
  "doc_id": "draft-v1",
  "work": {"work_id": "work:draft", "title": "Example draft", "external_ids": {}},
  "kind": "markdown",
  "version_role": "edited",
  "url": "local:draft.md",
  "path": "draft.md"
}]
```

## 四层 IR 和 QA

仓库跟踪 9 篇审查样板的可读 `ir.json`，其他批量结果连同清单和索引一起存放在 Git 已忽略的 `local/`。例如 `ingest --group dev` 默认写入 `local/corpus-dev`，随后用 `build-ir --corpus local/corpus-dev` 和 `verify-corpus --corpus local/corpus-dev` 处理这批结果。每个命令仍可显式指定 `--corpus`。

第一层保存块、句子及来源位置。第二层保存引文、公式、图表引用及识别出的量值、缩写和方法名。第三层将有语法作用的特殊节点暂时替换为单词，用英语模型解析后回绑原文，给出词元、依存关系、扩展名词短语和从句。第四层保存可按规则重建的关系，如引文附着、指向图表、相邻列表项、共享引文和话语标记。模型对从句关系、比较对象的判断仍需用原句复核。[IR Schema](../schema/ir.schema.json)

句子、量值和词元的字符起止位置都相对于所在块，区间左闭右开。名词短语向右扩展时，介词宾语所带的定语从句单列在 `attached_clauses` 中。同一对句子若共享多篇文献，每个引用键各有一条 `SHARES_CITATION` 边。

`verify-corpus` 校验四张索引、正文与 IR 的 Schema、节点和图表引用，以及标注、词元、句子和量值在正文中的字符位置。`content_sha256` 用来核对 IR 对应的正文版本。

入库时的通用 QA 检查词数相对基线的变化（参考范围 0.75–1.25）、可疑断段、缺失的图表或公式 LaTeX，以及按原页校正过的单元格。原因保存在 `manifest.json`。`verify-corpus --require-pass` 要求所有结果均为 `pass`，本批有两份为 `warn`。9 篇样板另有原页回归断言，运行 `python -m unittest discover -s tests` 可复查段落顺序、指定表格单元和数学符号。[样板原页断言](../tests/fixtures/page-checks.json) · [逐篇结果](PILOT.md)

## 跨会议分档评测

一个届次对应 `data/peer_editions/<会议-年份>/`。沿用 `work_id` / `doc_id` 和版本指纹，OpenReview 来源的 `work_id` 用 `openreview:<论坛 ID>`。跨年或跨会议的重投稿应另查相同文稿、题名和版本，已知重合需要登记。`doc_id` 绑定本次使用的版本，`source_form` 区分匿名 PDF、作者交稿时的匿名 Markdown 转录和评语公开前的 PDF 转录。原 PDF 或原稿成员指纹 `version_sha256`、已清理匿名引言指纹 `content_sha256` 各有独立用途。[可执行 Schema](../schema/peer_edition.schema.json) · [各届数据](../data/peer_editions)

| 文件 | 内容与使用者 |
|---|---|
| `manifest.json` | 来源、抽样总体、可用档次、各文件行数及 SHA-256。每届单独解释量表、样本和日期。 |
| `roster.jsonl.gz` | 每个抽中或登记的 ID 一行。记录匿名编号、来源定位、章节边界、文稿与引言指纹，原稿不可核验则保留原因。 |
| `inputs.jsonl.gz` | 每个可用匿名编号配一段引言及正文指纹。读者请求只接收 `introduction` 字段。输入行拒绝未声明字段。 |
| `outcomes.jsonl.gz` | 评测端保存原始官方标签、来源和届内有序档次。重复活动去重，冲突标记。可为 Oral/Spotlight/Poster，或对有依据的任务使用 Accept/Reject。撤稿、未公布、只有单档的情形均须单独处理。2027 放榜前此表为空。 |
| `early_scores.jsonl.gz` | 每篇的早期评分向量、届内量表、采集时点和来源。只对已填的原始有效分取算术平均。空值有独立状态。讨论后最终评分不能填入此表。 |
| `historical/reviews.jsonl.gz` | 规则研发专用。每行保留历史届次、正式审稿 ID、来源、文本指纹和选取的开放文字栏。引言与评语的已核实关联另存 `anchored_cases.jsonl.gz`，保留各自原句、位置及指纹。 |

ICLR 2027 的源清单固定了 2,048 个储备位置，其中 `prediction_prefix: 128` 记录首次签时的范围。Benchmark V1 的扩容清单沿用同一顺序，另列前 512 位的 `position`、原稿指纹和引言指纹，逐篇预测用 `blind_id` 对应。[512 位原稿清单](../reports/reviewer_criteria/formal/iclr-2027/v1-512/roster-512.jsonl.gz) · [两批签时记录](../reports/reviewer_criteria/formal/iclr-2027/v1-512/report.md)

新接一届时，先说明评测对象和档序，核实主会、分档和答辩前评分的出处，再登记抽样总体。选稿端能看见已公开档次以便分层抽样；研发和读者端只能读取各自获准的表。未放榜的一届只依据投稿 ID 抽样。输出同时保留原稿不可得、引言边界不清、早期分缺失和读者弃权。同届档对的排对率按论文计算，跨届绝不拼成一张高低标签表。[研究登记](../reports/reviewer_criteria/design.md)
