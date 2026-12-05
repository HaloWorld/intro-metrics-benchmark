# 复现本轮实验

直接打开同目录的 [report.html](report.html) 即可阅读。统计图、原答、引句和裁决都嵌在文件内。链接原页需要本机的登记版本 PDF，也可以使用逐篇提供的原始发布地址。

## 离线复算

从仓库根目录执行以下命令。项目使用 Python 3.12 和既有 Stage 5 分析环境，需 NumPy、SciPy、jsonschema 和 PyMuPDF。制作 HTML 只需要 Python 标准库。

```sh
.venv/bin/python -m scripts.introir_study replay
python3 scripts/introir_study/render.py
```

[cohort.json](cohort.json) 包含完整的 120 篇研发名册、抽样、排除、历史使用情况和文件指纹。[references.json](references.json) 是发出正式请求前锁定的参考答案，[protocol.json](protocol.json) 和 [freeze.json](freeze.json) 记录了规则与指纹。匿名原判和解盲前锁定指纹分别见 [blind_verdicts.json](blind_verdicts.json) 和 [blind_lock.json](blind_lock.json)。四项公式、图例、表行与连字的原页复核见 [page_readings.json](page_readings.json)。实际原答、裁决及证据存于 [papers.json](papers.json)，同篇统计存于 [summary.json](summary.json)，逐次强模型调用、使用量和请求指纹存于 [calls.json](calls.json)。

三份案例原图已嵌入 HTML。仓库也保留了 [figures](figures/) 中可放大查看的原图截图。有登记版本的 PDF 时，执行 `.venv/bin/python scripts/introir_study/figure_excerpts.py` 可按相同物理页和坐标重新生成。

## 重放采集

保留原运行的 `local/seed120/pdfs`、`local/corpus-dev`、Stage 4、Stage 5 的矩阵与缓存，以及 `local/introir-study` 时，已完成的强模型回包按请求指纹重放。原稿、完整 IR、图像和庞大的中间数据沿用仓库习惯保存在 Git 忽略的 `local/`。缺少这些本地材料时仍可用上面的离线复算命令。

```sh
.venv/bin/python scripts/introir_study/run.py review --workers 8
.venv/bin/python -m scripts.introir_study native formal
.venv/bin/python scripts/introir_study/run.py audit --workers 8
.venv/bin/python scripts/introir_study/audit_sources.py
.venv/bin/python scripts/introir_study/apply_page_readings.py
.venv/bin/python scripts/introir_study/seal_audit.py
.venv/bin/python -m scripts.introir_study summarize
.venv/bin/python scripts/introir_study/provenance.py
.venv/bin/python -m scripts.introir_study replay
python3 scripts/introir_study/render.py
```

无缓存的 B/C 与裁决通过已登录的官方 Codex CLI 0.172.0 运行，各题使用独立临时目录、禁用工具和项目指令。A 的新调用使用仓库原有的 OpenAI API 及 `OPENAI_API_KEY`，原快照为 `gpt-5.4-mini-2026-03-17`。已有回归缓存校验 SHA-256；重放不会改写 Stage 5 的原缓存。缺少凭证的调用记为缺失。

[参考题构建代码](../../scripts/introir_study/reader.py) 和 [提示词](../../scripts/introir_study/protocol.py) 随库提供。匿名裁决的决定性引文若没有对上物理页，单独的引文复核只核实已锁定的判词，不能改变判词或替参评模型补证据。初次运行依次完成排除在外的 pilot、reference、原页转录复核和 seal，再运行正式评测。复算本次固定题应直接使用已交付的 references.json；重新抽取模型参考答案会产生一个新的实验。

## 第二次模型盲核

首次结果解盲后，另行登记了[补充方案](secondary_protocol.json)。第二位模型重新核对 20 篇旧稿和按领域抽中的 10 篇主实验论文。完整的匿名意见、两种融合输出、第二次裁决及来源检查都在 [secondary.json](secondary.json)。上面的离线复算命令会校验这些记录和配对统计。

若要用本地原稿与调用缓存重放第二次盲核，从仓库根目录执行以下命令。本组使用独立缓存及调用账目。

```sh
.venv/bin/python scripts/introir_study/robustness.py judge
.venv/bin/python scripts/introir_study/robustness.py report
```
