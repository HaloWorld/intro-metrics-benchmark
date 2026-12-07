# 引言评测审计复现

直接离线打开 [report.html](report.html)。案例原句、证据、四张主图和诊断与争议题的原页截图已经嵌入。逐条 PDF 链接指向本机同版本文件，机器未缓存原稿时可使用论文的发表地址。

## 离线复算

在与上轮相同的 Python 3.12 环境中，从仓库根目录运行。核对统计需要 NumPy、SciPy、PyMuPDF 与 jsonschema。重建 HTML 只需 Python 标准库和本次交付的图片。

```sh
.venv/bin/python scripts/introir_audit/results.py replay
python3 scripts/introir_audit/report.py
```

如需根据统计重画 SVG，可运行 `python3 scripts/introir_audit/plots.py`，需要 Matplotlib 和可用的中文字体。两篇诊断稿和构造争议题的原图裁图、已回查案例的正文片段及算术复核由 `.venv/bin/python scripts/introir_audit/source_calculations.py` 重建。图 4 的原句和评分展开面板由 HTML 生成器生成。

## 实际调用顺序

沿用上轮的版本锁定 PDF、IntroIR 和官方 Codex CLI 0.172.0。每次调用使用独立临时会话，论文、旧回答与新裁决分别保存在各自限定的输入中。实验不使用网页、外部历史评语或在线检索。裁判包隐藏意见作者及方法名，原版 PDF 仍带有论文署名。新调用的完整回包、页图和逐篇检查点在 Git 忽略的 `local/introir-judge-audit/`，旧实验的文件保持原样。服务端只能确认公开模型标识、推理档位与实际用量，无法锁定不可变服务快照。

```sh
.venv/bin/python scripts/introir_audit/study.py prepare
.venv/bin/python scripts/introir_audit/study.py new-refs
.venv/bin/python scripts/introir_audit/study.py lock
.venv/bin/python scripts/introir_audit/study.py new-lock
.venv/bin/python scripts/introir_audit/study.py exam
.venv/bin/python scripts/introir_audit/study.py exam-lock
.venv/bin/python scripts/introir_audit/study.py exam-check
.venv/bin/python scripts/introir_audit/key_challenge.py
.venv/bin/python scripts/introir_audit/study.py grade
.venv/bin/python scripts/introir_audit/study.py check
.venv/bin/python scripts/introir_audit/study.py diagnose
.venv/bin/python scripts/introir_audit/study.py new-read
.venv/bin/python scripts/introir_audit/study.py new-grade
.venv/bin/python scripts/introir_audit/study.py new-check
.venv/bin/python scripts/introir_audit/seal_natural.py primary regression new
.venv/bin/python scripts/introir_audit/results.py
.venv/bin/python scripts/introir_audit/source_calculations.py
.venv/bin/python scripts/introir_audit/provenance.py
python3 scripts/introir_audit/expert.py
python3 scripts/introir_audit/plots.py
python3 scripts/introir_audit/report.py
```

用于本次复算的答案已锁定。复跑相同请求会优先使用已校验的本地回包。新的模型采样可能给出不同的参考或判词，应放到另一个实验目录，不能用它们覆盖本轮锁定文件。

[预登记](registration.json) · [构造题与独立答案键](control_keys.json) · [原裁判试卷结果](exam_answers.json) · [缓存稿预设要点](cached_references.json) · [前瞻名册](prospective_roster.json) · [前瞻预设要点](new_references.json) · [逐篇结果](papers.json) · [配对统计](summary.json) · [额外核验和调用顺序](provenance.json) · [专家盲审包](expert.html) · [离线浏览器验收记录](browser_check.json)
