# 引言审稿指标诊断实验

[打开中文报告](report.html) · [逐篇系统原答和指标结果](systems.json) · [逐对验证结果](validation.json) · [独立参照与争议](reference_keys.json) · [匿名专家评审表](expert_review.html)

## 离线复算

在仓库根目录，使用前两轮实验的 Python 环境运行。统计重放需要 NumPy、SciPy、PyMuPDF 和 jsonschema，重建 HTML 只需 Python 标准库及已提交的 SVG。重放从旧盲包的意见 ID 和两轮裁决重新核对背景计数，再从两次左右交换的原判词重算全部配对结果。

```sh
.venv/bin/python scripts/metric_diagnosis/score.py replay
python3 scripts/metric_diagnosis/render.py
```

[实验状态与文件索引](progress.json)记录全部完成的盲票和逐例数据入口。正式结果和门槛判定使用下列专用文件。

如需从统计值重画图，使用有 Matplotlib 和中文字体的 Python 运行 `scripts/metric_diagnosis/plots.py`。图中文字已嵌入 SVG，浏览报告不需要该绘图环境。

## 实测顺序

起点为 `dcf2a4744c701fcff9b11be5426d542b3fa11cff`。[预登记](registration.json)保留抽样种子、逐篇角色、模型、旧文件和提示指纹。[执行说明](execution_notes.json)记录系统比较的解释门槛。原有 600 篇测试稿及 70 篇历史留出稿继续封存。本轮使用研发库内的同版论文，读取原有意见，两套系统均未重写答复。

有同版 PDF 和本次逐步缓存的环境，可从以下命令恢复。真实模型调用经仓库已有的独立客户端完成，每个呈现用独立会话。命令验证输入指纹。历史的同一请求优先读取已完成的回包。全新采样不会保证逐字相同，应另设实验目录。先运行 prepare 与 references 获取稿件读数和独立参照，再核验物理页。C06-2024 的量词以原版第 9 页定义为准，逐字引文的文本层失败也单独保存。

```sh
.venv/bin/python scripts/metric_diagnosis/run.py prepare
.venv/bin/python scripts/metric_diagnosis/run.py references
.venv/bin/python scripts/metric_diagnosis/sources.py
.venv/bin/python scripts/metric_diagnosis/calculations.py
.venv/bin/python scripts/metric_diagnosis/run.py lock
.venv/bin/python scripts/metric_diagnosis/run.py binary
.venv/bin/python scripts/metric_diagnosis/run.py pairs
.venv/bin/python scripts/metric_diagnosis/run.py secondary
.venv/bin/python scripts/metric_diagnosis/score.py validation
.venv/bin/python scripts/metric_diagnosis/run.py natural
.venv/bin/python scripts/metric_diagnosis/score.py natural
.venv/bin/python scripts/metric_diagnosis/calculations.py
python3 scripts/metric_diagnosis/expert.py --portable
.venv/bin/python scripts/metric_diagnosis/provenance.py
.venv/bin/python scripts/metric_diagnosis/interpret.py
python3 scripts/metric_diagnosis/plots.py
python3 scripts/metric_diagnosis/render.py
```

正式评分曾遇到 HTTP 429。恢复时为两个批次共用四个调用位置，相邻启动相隔至少三秒，并等待服务端给出的退避期。客户端的等待上限由 420 秒延至 1800 秒，模型、推理设置、提示、图片和缓存指纹均沿用冻结值。失败或中断的尝试保留在账本，只有返回完整答卷的会话参与统计。

## 证据和盲包

- [背景数字逐篇重算](prior_recount.json) · [试题及原意见来源](controlled.json) · [答案键锁](validation_key_lock.json) · [正式评分结果锁](validation_result_lock.json)
- [十篇事实键的原稿核对](physical_fact_checks.json) · [诊断稿引文上下文与机械定位结果](diagnostic_source_index.json) · [独立算术与有限枚举](diagnostic_calculations.json) · [公式盲票与原版量词](typeset_ballot_check.json)
- [留出单条评分和仲裁](validation_ratings.json) · [留出左右盲选原票](validation_ballots.json) · [十六篇及指定分母案例的独立读稿](deep_readings.json) · [四十篇系统盲选原票](retrospective_ballots.json) · [4 篇待定的逐项原因](pending_papers.json)
- [调用账本](calls.json) · [限流与恢复记录](transport.json) · [稿件版本、盲包输入和时间顺序](provenance.json) · [离线打开与干净检出复算记录](verification.json)

专家可单独打开评审表，也可运行 `python3 scripts/metric_diagnosis/expert.py --portable`，得到 `local/introir-metric-diagnosis/anonymous-expert-packet.zip`。包内有独立入口、80 对匿名完整意见和 40 份指纹一致的 PDF。填好的判词由专家自行导出。本轮没有收到人类答卷。组织者映射保存在报告目录，未进入外发盲包。
