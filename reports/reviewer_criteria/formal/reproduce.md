# 从逐篇原答复算

仓库根目录使用 Python 3.12、NumPy 2.5.5、SciPy 1.18.1 和 jsonschema 4.26.0。新环境可用 `uv run --python 3.12 --with numpy==2.5.5 --with scipy==1.18.1 --with jsonschema==4.26.0 python` 替换命令中的 `.venv/bin/python`。源数据重建另加 `--with pyarrow==26.0.1`，逐案原 PDF 核验另加 `--with pymupdf==2.2`。本报告的读者设置、唯一候选、原稿顺序和统计口径在首次调用前登记。本地提交 `aebc017` 固定读者与回顾性名单。[登记原文](protocol.md) · [逐文件指纹](freeze.json) · [第三轮量表原文](../historical_pilot3/rubric.md)

## 离线复算

要一次核验完整交付，运行 `.venv/bin/python scripts/reviewer_criteria/verify_formal_offline.py`。本次已在只含 Git 跟踪材料的临时目录关闭 Python 外网、删除派生结果后重算，15 个文件逐字节一致。签时回执的离线核验需要 PATH 中的 `openssl` 和系统信任的 CA 证书包。

以下命令对照已归档的原始答卷逐篇定位引文，再从全部登记位置重建统计。同一届的差值使用完全相同的论文。多档时每个高低档组合占相同权重。

```sh
.venv/bin/python scripts/reviewer_criteria/formal.py freeze
.venv/bin/python scripts/reviewer_criteria/verify_editions.py
.venv/bin/python scripts/reviewer_criteria/program_snapshot.py
.venv/bin/python scripts/reviewer_criteria/evaluation.py iclr-2026
.venv/bin/python scripts/reviewer_criteria/evaluation.py neurips-2021
.venv/bin/python scripts/reviewer_criteria/formal_audit.py
.venv/bin/python scripts/reviewer_criteria/diagnose.py pairs
.venv/bin/python scripts/reviewer_criteria/diagnose.py verify
.venv/bin/python scripts/reviewer_criteria/formal_report.py iclr-2026
.venv/bin/python scripts/reviewer_criteria/formal_report.py neurips-2021
.venv/bin/python scripts/reviewer_criteria/seal2027.py verify
.venv/bin/python scripts/reviewer_criteria/verify_transport.py iclr-2026
.venv/bin/python scripts/reviewer_criteria/verify_transport.py neurips-2021
.venv/bin/python scripts/reviewer_criteria/verify_transport.py iclr-2027
.venv/bin/python scripts/reviewer_criteria/formal_report.py summary
```

每届的 `lock.json` 固定全部尝试位置与可用输入。`structured.jsonl.gz`、`direct.jsonl.gz` 是模型首份原答及调用凭据，逐项引文、保留意见与半分理由均可查看。ICLR 2026 的黑盒原答来自旧报告。`paper_results.jsonl.gz` 含论文 ID、三线分数、引文定位、有效性和每篇对排序差值的贡献。`results.json` 列单线、两模型共同有效、三线共同有效、各档对、全部尝试的缺测界限与 9,999 次重抽样区间。区间以论文为单位，同篇论文涉及的所有两两比较一起抽动。[旧黑盒原答](../../peer_tier_benchmark/margin_main_readings.json) · [全届人类锚点](../../peer_tier_benchmark/results.json)

差值统计中的 `1` 表示新方法把排反的一对完全改对，`0.5` 表示把排反改成并列、或将并列改对。`-1` 与 `-0.5` 为相反方向。`0` 包括两方法同对、同错和同样打平。逐案诊断先按每篇论文在所有异档配对中的平均贡献选稿，再打开早期评语。两项改对一篇和改对一对的计数不能互换。

## 核对数据来路

```sh
.venv/bin/python scripts/reviewer_criteria/fetch.py iclr27.parquet
.venv/bin/python scripts/reviewer_criteria/fetch.py iclr27-direct.parquet
.venv/bin/python scripts/reviewer_criteria/prospective.py
.venv/bin/python scripts/reviewer_criteria/formal.py register iclr-2027
.venv/bin/python scripts/reviewer_criteria/fetch.py re2-train.parquet
.venv/bin/python scripts/reviewer_criteria/fetch.py re2-test.parquet
.venv/bin/python scripts/reviewer_criteria/editions.py nips21
.venv/bin/python scripts/reviewer_criteria/fetch.py iclr26-early-reviews.parquet
```

ICLR 2026 重用旧实验从匿名 PDF 切出的原样引言，多种版本的核验路径逐篇保留。NeurIPS 2021 对照保留原生三档，原稿和答辩前分数各有单独来路。2027 的 10 月归档只含论文，先锁 ID，再以同一 PDF 的原始文本核对匿名页眉、引言和有编号的下一节。从清理版截取两节之间的正文。原 PDF、两份转录及最终提供给读者的引言各有指纹。论文文本层可以离线复算，原 PDF 文件本身仍由原始来源提供。[跨会议数据说明](../../../docs/DATA_SCHEMA.md) · [2027 来源说明](https://huggingface.co/datasets/woog/open-text-detector-papers/blob/b9bfffba0c81927866a747d48c6c259fb42edd76/README.md)

如有原稿缓存及固定的早期评语快照，运行 `diagnose.py prepare` 后再运行 `diagnose.py verify-source`，可以将每个案例的引言、评语和正文引句重新定位到完整来源；离线报告本身只需仓库内的逐篇档案。

## 独立复读与事前封存

另行发起模型复读需已登录的相同版本客户端和模型额度。已归档的原答优先复用。逐篇会话之间没有共享内容，读者只接收匿名引言与该条线的评分指令。代入新模型或新提示词属于新实验。

```sh
.venv/bin/python scripts/reviewer_criteria/formal.py structured iclr-2026
.venv/bin/python scripts/reviewer_criteria/formal.py structured neurips-2021
.venv/bin/python scripts/reviewer_criteria/formal.py direct neurips-2021
.venv/bin/python scripts/reviewer_criteria/formal.py structured iclr-2027
.venv/bin/python scripts/reviewer_criteria/formal.py direct iclr-2027
.venv/bin/python scripts/reviewer_criteria/formal_audit.py --run
```

2027 两条线完成后登记全部 128 个位置，弃权也保留。`seal2027.py issue` 只将整包 SHA-256 作为 RFC 3161 消息摘要送至时间戳服务。仓库保存可重建封包的逐文件清单、二进制签名回执和签发时间，核验使用操作系统信任的 CA。请求正文为 59 字节，含算法、32 字节摘要及协议字段。任何人都可在本地重建相同的包并核验摘要。[DigiCert 签时服务说明](https://knowledge.digicert.com/general-information/rfc3161-compliant-time-stamp-authority-server)

```sh
.venv/bin/python scripts/reviewer_criteria/seal2027.py tar --output /tmp/intro-2027-predictions.tar
.venv/bin/python scripts/reviewer_criteria/seal2027.py verify
```

## 放榜后核对

官方计划在 2026 年 12 月 16 日通知作者。公开日、公开录取决定和公开展示档可能不同。按发起人 12 月 7 日的决定，收到通知后才开始核对。先核验事前签名，再从只含决定的官方导出核对已登记的 128 个 ID。每条官方依据包括 `id`、`label`、`source`、`published_at`（含时区、有来源的公开时间）。状态可为 accept、reject、poster、spotlight、oral、withdrawn、desk reject、not public、conflicting。只在已有真实标签的子集算两种问题，分别给出全部 128 的覆盖情况。若能取得已核对时点的早期数值，单独导入 `--early-numbers`，保留评语隔离。[ICLR 官方日程](https://iclr.cc/Conferences/2027/AuthorGuidelines)

```sh
.venv/bin/python scripts/reviewer_criteria/after_release.py /path/to/official-decisions.jsonl
```
