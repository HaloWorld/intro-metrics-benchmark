# 从逐篇原答复算

仓库根目录使用 Python 3.12、NumPy 2.5.5、SciPy 1.18.1 和 jsonschema 4.26.0。新环境可用 `uv run --python 3.12 --with numpy==2.5.5 --with scipy==1.18.1 --with jsonschema==4.26.0 python` 替换命令中的 `.venv/bin/python`。源数据重建另加 `--with pyarrow==26.0.1`，逐案原 PDF 核验另加 `--with pymupdf==2.2`。本报告的读者设置、唯一候选、原稿顺序和统计口径在首次调用前登记。本地提交 `aebc017` 固定读者与回顾性名单。[登记原文](protocol.md) · [逐文件指纹](freeze.json) · [第三轮量表原文](../historical_pilot3/rubric.md)

## 离线复算

运行 `.venv/bin/python scripts/reviewer_criteria/verify_formal_offline.py` 可核验 Benchmark V1 的完整交付。程序在只含 Git 跟踪材料的临时目录关闭 Python 外网，从原答重算 22 个派生文件，并逐字节比较。模型首答和 DigiCert 签名是原始证据，其字节通过签名与包内指纹核验。两份回执的离线核验需要 PATH 中的 `openssl` 和系统信任的 CA 证书包。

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
.venv/bin/python scripts/reviewer_criteria/expand2027.py register
.venv/bin/python scripts/reviewer_criteria/seal2027_512.py verify
.venv/bin/python scripts/reviewer_criteria/formal_report.py iclr-2027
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
.venv/bin/python scripts/reviewer_criteria/expand2027.py structured
.venv/bin/python scripts/reviewer_criteria/expand2027.py direct
.venv/bin/python scripts/reviewer_criteria/formal_audit.py --run
```

2027 保留两份独立封包。第一份覆盖位置 1–128。第二份沿用登记 `39b1ecb`，完整覆盖 1–512 位。扩容脚本的读者只接受 129–512 位中通过原有取稿规则的匿名引言，原 128 位的两套答卷分别取自旧封包。两包的逐篇预测解压后，前 128 行逐字节相同。源稿缺失、被认出、证据或格式校验失败均留在各自原位置。[逐批人数与完整预测](iclr-2027/v1-512/report.md) · [扩容登记](iclr-2027/v1-512/protocol.md)

首次封存时，`seal2027_512.py prepare` 从本地客户端首答独立重建两份新增原答文件，逐篇核对实际请求指纹，再从传输回执清点每次调用。`seal2027_512.py issue` 将完整新包的 SHA-256 摘要提交给 DigiCert。请求正文为 59 字节，只有固定协议字段和 32 字节摘要。全新检出只需使用下列离线命令。已归档的原始签名可反复核验。[DigiCert 签时服务说明](https://knowledge.digicert.com/general-information/rfc3161-compliant-time-stamp-authority-server)

```sh
.venv/bin/python scripts/reviewer_criteria/seal2027.py tar --output /tmp/intro-2027-predictions.tar
.venv/bin/python scripts/reviewer_criteria/seal2027.py verify
.venv/bin/python scripts/reviewer_criteria/seal2027_512.py tar --output /tmp/intro-2027-v1-512.tar
.venv/bin/python scripts/reviewer_criteria/seal2027_512.py verify
```

## 放榜后核对

官方计划在 2026 年 12 月 16 日通知作者。按发起人要求，收到通知后才手工核对。默认核验新版签名，再用只含官方决定的导出核对已登记的 512 个 ID，并报告全部 512 位的覆盖情况。若单独复算首批，使用 `--positions 128` 和该批的标签文件。每条依据包括 `id`、`label`、`source`、`published_at`（含时区、有来源的公开时间）。状态可为 accept、reject、poster、spotlight、oral、withdrawn、desk reject、not public、conflicting。只在已有真实标签的子集算录用或展示档的排对率。若能取得已核对时点的早期数值，单独导入 `--early-numbers`，保留评语隔离。[ICLR 官方日程](https://iclr.cc/Conferences/2027/AuthorGuidelines)

```sh
.venv/bin/python scripts/reviewer_criteria/after_release.py /path/to/official-decisions.jsonl
```
