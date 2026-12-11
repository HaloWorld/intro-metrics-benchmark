# Introduction revision pilot

This closed v1.2.0-line pilot compared separate introduction scores with blinded, order-swapped revision judgments. Replay a completed private batch with `.venv/bin/python -B -m evaluation.revision_pilot.analyze_pilot --work "$batch_dir"`.

The historical study environment and private inputs are described in the [replay notes](../reliability_audit/README.md#historical-replay-environment).

## 引言改稿比较小试

在同一批稿件上比较两种判断。路线 A 分别给两个版本打一次冻结 V1 引言分。路线 B 将两个版本放在一起读，两次交换左右顺序。两位领域读者独立标出变化句及遗留缺口，供判断方向和逐句核查。这是小试，数据用于发现问题和估计后续实验需要多少材料。

## 材料与读者包

从仓库根目录运行，使用已安装项目依赖的 Python。八个入口均接受 `--work`。默认 `local/revision-pilot/` 指向三篇冒烟归档。新批次使用单独目录，默认读取该目录下的 `manifest.jsonl`。工作目录下的原稿、密钥、读者填写表、回执、缓存及分析产物均由现有 Git 忽略规则排除。只将各自的 ZIP 交给对应读者。

```sh
batch_dir=local/revision-pilot-b1
.venv/bin/python -m evaluation.revision_pilot.prepare_pilot --work "$batch_dir"
.venv/bin/python -m evaluation.revision_pilot.export_blind_pack --work "$batch_dir"
.venv/bin/python -m evaluation.revision_pilot.run_pilot --work "$batch_dir" --dry-run --budget-usd 10
.venv/bin/python -m evaluation.revision_pilot.analyze_pilot --work "$batch_dir" --preview
```

[清单模板](manifest.template.jsonl) 包含三类记录。每篇独立论文只能有一行。用稳定的论文 ID 识别同源修订稿。两条源路径相对于清单文件，也可使用绝对路径。每对使用同一格式 `tex`、`pdf` 或 `txt`。TeX 使用带齐本地依赖的主文件。只改措辞对照的 `new_source` 填润色版，真实修订的方向由读者判定。逐字相同对照须满足源文件字节与送评引言均一致。

冒烟批次各类一篇，用于验证流程。B1 有十篇独立论文，含一对可核实的真实改稿、六对强润色和三对同稿。真实改稿沿用冒烟中的两份 TeX，九篇对照取自历史开发集的不同论文。六对润色中五对改写全文，一对改写开头与结尾的完整论述。负责人可在 B1 目录的 `sample_review.md` 查看样本表，在 `provenance.json` 核对来源、历史评分与逐篇语义核查，在 `diffs/` 逐句比对。本批的真实改稿只有一篇。

准备程序通过产品本地入口读取稿件，再统一用 `source.prepare(..., "intro", anonymity="author")` 去敏及编号。登记原文件、去敏全文及有序编号块的 SHA-256，并保存输入处理代码的指纹。技术筛查阻断、重复论文、共用全文指纹、对照类型冲突会中止整批准备。负责人还应核实论文身份、修订标记和措辞对照的来源。这些事项仅凭文件指纹无法查全。

固定随机种子首次在本机生成。真实修订在 A、B 两侧的新稿数至多差一篇。轮换在每类分别随机，参与者编号为带密钥的散列。唯一的事前方向映射在权限为 0600 的 `blind_key.json` 中。相同输入重跑复用原映射。已经发出的批次应保留整套文件，换稿或换规则须登记为新批次，避免把旧答卷配给新材料。

两份 ZIP 在所选目录的 `blind_packs/`。各包只含匿名编号全文 `read.md` 和独立填写表 `ballot.json`。将两份回件各存为一个新文件，保留模板。回收时运行：

```sh
.venv/bin/python -m evaluation.revision_pilot.import_human --work "$batch_dir" \
  "$batch_dir/returned/reader-1.json" "$batch_dir/returned/reader-2.json"
```

程序要求每篇有两份完整、属于本批次且读者编号不同的填写表，核对句子编号和理由。两人同向时确定方向，有一人判明显即记明显，否则记轻微。两人均判平记无变化。一胜一平或相反方向均保留为读者分歧。全体论文计五档精确一致率及线性加权 κ，按旧明显好至新明显好的五档对齐。κ 分母为零时记 null。人类参考结果单独保存在 `human_gold.json`。

## 请求、复用与费用

主试为每篇四次同步请求。默认和 `--dry-run` 均仅作清单核对。首次主试清单写入 `request_plan.json`，其中含四槽位请求指纹、规则指纹、预计费用和预留金额。主试实际执行需要用户明确确认，再在相同命令使用 `--submit`。可分别用 `run_single_diff.py` 和 `run_pairwise_swap.py`，两条路线共用一个预算。每个文件也支持通过相对路径直接运行。

- A 的请求正文复用产品 `request_for("v1", …)`。引文、半分和范围角色由产品 `intro_result` 与冻结量表核验。总分差采用 B 版减 A 版，保留四个有符号分差、绝对分差之和（L1）、双方核心主张、原句和保留意见。
- B 的两次请求使用同一提示词和[严格 Schema](pairwise.schema.json)，仅交换 X 与 Y 的编号全文。每条引用按所属版本核对，要求原句在完整引言中逐字唯一定位。无双侧实质差异支持的胜负判定记技术缺测。对措辞、长度或口号的偏爱可在润色对照上直接核查。两次指向同一胜方才判胜。互相矛盾和一胜一平都判无法区分，各有独立标记。任一序有技术缺测，整对 B 记缺测。
- 使用产品同款 `gpt-6.2-sol` 和 medium 推理。每篇论文下的每条路线、每个槽位有专属缓存和请求防重标识。相同正文的不同槽位仍独立送评，要求不同的响应 ID。原始服务回执、结构校验结果与用量保存在 `receipts/<匿名编号>/<路线>/<槽位>/`。识别稿件、材料不可用、引文或结构失败、请求失败分别保留原因。失败槽位按原始回执计缺测。
- 首次登记时，`request_plan.json` 和 `budget.json` 同时记录本批限额。新批次默认 **USD 10**，可在首次清单指定 `--budget-usd`。B1 为 USD 10，原冒烟批次仍按当时的 USD 50 登记。每批的两条主路线和可选追查共用本批账本。`budget.json` 在进程间加锁，每次提交前先预留。费用估算按请求字节数、典型输出长度和产品内置同步费率折算。预留按 UTF-8 字节数加 4,096 个输入 token 余量、最高适用输入档和完整输出上限计算。已知用量改计回执实价，断连或账单未知继续占用预留。中断后先复用已有回执，有可能已经提交的未知请求不自动重发。正常恢复不重复计费。不要删除账本或原始回执再重试。

可选追查通过 `run_regrade.py --work local/revision-pilot-b1 --dry-run` 单独查看。每篇固定 Version A，独立取证两次，然后对每套主张、原句编号和证据角色各判两次。四次重判使用相同指令。请求中不含原分或理由。专用重判表只收可用性标记、排除原因、四维保留意见、评分理由、半分理由、档位和改写建议。程序回填原取证的核心主张、各维选句及范围/结果角色，再执行产品 V1 核验。如果取证缺测，依赖它的两个槽位跳过。该入口默认不随主试执行，冻结证据的确切请求和费用等取证返回后才能确定。

## 产品级问题记录

产品的 `source.prepare()` 可产生带 `[URL]` 或 `[redacted]` 的编号块，`Evidence.locate()` 会拒绝引用包含这些占位符的原句。冒烟同稿 `facets.txt` 的 `I0004` 含 `[URL]`，该对四个槽位都因引文失败计缺测。新批准备在编号后逐块使用产品的 `REDACTION` 检查，遇到匹配即报告文件名、所有命中块号及片段，阻断整批封存。冒烟归档保留当时的缺测记录。

## 分析与离线测试

```sh
.venv/bin/python -m evaluation.revision_pilot.analyze_pilot --work "$batch_dir"
.venv/bin/python -m evaluation.revision_pilot.analyze_pilot --work local/revision-pilot \
  --preview --output-dir "$batch_dir/smoke-replay"
.venv/bin/python -m pytest -q tests evaluation/revision_pilot \
  -o cache_dir="$batch_dir/test-cache" --basetemp="$batch_dir/test-tmp"
```

两位盲评回件与主试请求均已处理后生成正式 `report.md` 与 `summary.json`。准备期间使用 `--preview`，待运行、读者待回收、无法区分与实际技术缺测分别显示。统计单位为一篇论文。主表按样本类型、参考方向和改动幅度列出互斥结果及各自分母。模型判平始终进入“无法区分”；人工也判无变化时另计正确平局。人工无变化却宣称有方向记“无变化误报”，与真有方向却判反分列。读者分歧保留，无法给出的正确率不补值。

路线 A 在每类材料中分别报告绝对分差等于 0、0.5、1.0、大于等于 1.5 的原始结果，技术缺测另列。L1 分布和总分相同但 L1 大于零的对数揭示分项抵消。路线 B 误报率的分母分别为全部润色对照、以及人工判无变化的真实修订，技术缺测保留。润色版偏好另外计算。逐字相同对照单列展示。逐对表将两位读者的变化和缺口原句、路线 A 的分项与保留意见、路线 B 两种顺序引用的原句并排展示，供核实科学解释。路线 A 的每个维度并列展示评分理由、半分理由、保留意见和原句。旧版结果缺理由时，从同槽位的原始回执恢复并核对原分、主张与引文；报告可另存到 `--output-dir`。少量样本的比例不宜用于宣布半分升降可靠。
