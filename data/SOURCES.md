# 材料与版本

## 固定名单的依据

`~/Downloads/Intro/Introduction_Optimizer_Audit.json` 是本仓库索引的来源。用 `python3 scripts/index_audit.py "$HOME/Downloads/Intro/Introduction_Optimizer_Audit.json"` 可重建 `papers.json`。索引只导入识别论文与版本需要的字段。

| 审计字段 | 保留的身份与版本 |
|---|---|
| known_originals | 原有 100 篇的 id、old_split、题名、原 PDF 链接、source_sha 和引言边界。校准 ID 分散在 I001–I100 之间。 |
| new_paired_papers | 8 篇 dev、16 篇 test、16 篇 reserve_test。保留同一 ID 下两种版本的配对、原版 PDF、已记录的引言文本、视觉摘页和改稿指纹。 |
| last_trial | F01–F16，原稿和改稿沿用同一 ID 和原有版本角色。保留原版 PDF 指纹、引言起止页和 edited_sha。 |

统计和历史读者答卷仍在原审计文件。包括旧 100 篇的 observed_decision、two_reader_panels，N/R 的 versions，F 的 answers。这些是历史模拟读者材料。N/R 的 versions 在此用来核对角色键；其中的自由答卷不能视为原稿或改稿文本。日后接入修订材料，应匹配版本指纹；审计记录里的局部修改说明只作线索。

## 本机材料

| 文件 | SHA-256 | 本轮用途 |
|---|---|---|
| `~/Downloads/Intro/Introduction_Optimizer_Audit.json` | `58f17530112a108d84135141e1868e0f34fc742d78a3756c079ff6fc847b4d4b` | 恢复原名单、分组、版本和边界 |
| `~/Downloads/Intro/Introduction_Optimizer_Report.html` | `0817523af3bb3d91bc0b3f670d88eee997901f67474382690fcf90284fe21b8a` | 登记历史报告及逐篇卡片入口 |
| `~/Downloads/Publication_System_论文引言评分规范.md` | `968d4aa8226bd0f7a8f7e1fdf4fe1d4425ffba87c932b552bc3be6b4a39aa980` | D4 要求把结果与对照配对 |
| `~/Downloads/PolyU/SIAM 风格论文润色流程：多轮 Prompt 模板.md` | `6fb4d39fdbe7f6b88da4922fe7af8f05c1cb8a241351884241838837dbfcc3b4` | 第 2 轮要求与最接近的旧结果正面比较 |
| `~/Downloads/Intro/Introduction_Optimizer_Rubric.md` | `1c344467d0fe49a91b7424e77d84f9f038c8cb3a2c94fe516e1d8c3e1b9379c3` | 保留历史评分规范的出处 |

在本机检查的工作区、相邻项目和下载目录中未找到两份指定 ZIP 与《论文引言100篇_逐篇评分与证据.xlsx》。校准原文已从同版来源补齐。70 篇的包和工作簿留到相应阶段接入。未来取得的原始包可以放在 `local/incoming/`，保留原文件名。其他扩样报告里的论文不计入本项目。

## 30 篇实际输入

- **27 篇**位于 `local/pdfs/<ID>.pdf`。逐份使用本地 PDF 字节计算 SHA-256，与审计的 source_sha 完全相同。22 篇取自审计所列 PDF 地址。另 5 篇 I001、I007、I042、I049、I058 从出版社、PMC 或高校档案取得。逐篇备用地址见 [recovery.json](recovery.json)。
- **3 篇** I012、I016、I067 位于 `local/archive/<ID>.txt`。以审计 PDF 的 SHA-256 精确查询公开档案，分别核对返回行的 OpenReview ID、档案标注的 PDF 指纹、完整逐页文本的 SHA-256 及 Introduction / 下一节标题。此处获得了同版文本，尚未在本机验算这三份 PDF 的原始字节。所用数据为 direct 配置，提取方式为 poppler-bbox-layout。记录的版本及三份文本指纹见 [recovery.json](recovery.json)。[公开文本档案](https://huggingface.co/datasets/woog/open-text-detector-papers/tree/b9bfffba0c81927866a747d48c6c259fb42edd76/direct)
- 逐页读取范围在 [calibration-sections.tsv](calibration-sections.tsv)。p 和 L 都从 1 开始，p 指 PDF 物理页，L 指该页按指定读取方式得到的非空文本行。保留跨页正文并绕开图注、作者脚注、匿名稿边栏行号及下一节。I001 引言最后一页只剩缩略语表，I013 所引的第 3 页图 2 留在原 PDF 中。第一轮只扫描连贯正文。
- 对 I021 的绕图排版、I084 的双栏边界以及 I022、I023、I086 的关键段落做了原页目视复核。PDF 文本层个别行会粘词，数学公式的上下标也可能展平。所有登记的误报和漏报均可在原行中定位。新指标如依赖公式、图表或逐字分词，需要重新验证相应输入。
