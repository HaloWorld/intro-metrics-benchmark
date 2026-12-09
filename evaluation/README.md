# 持续评测

本目录维护 Benchmark V1、ICLR 2027 放榜后核验和参考线标定。作者工具只读取随安装包发布的版本化标准。这里的读者、逐篇材料、统计代码和本地原件均可独立于作者工具运行。

## Benchmark V1

从仓库根目录开始。评测使用单独的 Python 3.12 环境，复算需要 OpenSSL 和系统信任的 CA 证书。安装完成后可以断网执行。

```sh
cd evaluation/benchmark_v1
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python scripts/reviewer_criteria/verify_formal_offline.py
```

总验收从 Git 跟踪材料重建 22 个文件，包括历史分档结果、原 128 位以及扩展至 512 位的封存证据。成功时逐字节匹配。封包清单覆盖的旧程序保留了签名时的原始字节和相对路径，用于验签。原始读者、范围、统计口径和逐篇结果可分别查看。[登记](benchmark_v1/reports/reviewer_criteria/formal/protocol.md) · [结果](benchmark_v1/reports/reviewer_criteria/formal/report.md) · [逐项复算](benchmark_v1/reports/reviewer_criteria/formal/reproduce.md)

### ICLR 2027 放榜后核验

固定名单前 512 位中，两套读法共同有效 451 篇。首批 128 位在扩容包中保持原样。以下命令在 `evaluation/benchmark_v1` 执行。验签随时可做，最后一条仅在收到通知、取得带来源和公开时间的官方决定后执行。

```sh
.venv/bin/python scripts/reviewer_criteria/seal2027.py verify
.venv/bin/python scripts/reviewer_criteria/seal2027_512.py verify
.venv/bin/python scripts/reviewer_criteria/after_release.py /path/to/official-decisions.jsonl
```

放榜前的时间门禁保留。默认核对全部 512 位，未公开、撤稿及缺测按登记口径列出。官方标签文件每行含 `id`、`label`、`source` 和带时区的 `published_at`。可独立导入审稿前期数值，命令详见逐项复算文档。[封存人数与摘要](benchmark_v1/reports/reviewer_criteria/formal/iclr-2027/v1-512/report.md) · [签时记录](benchmark_v1/reports/reviewer_criteria/formal/iclr-2027/v1-512/timestamp.json)

## 参考线标定

从仓库根目录执行。用仓库内材料复算仅需 Python 标准库，会核对 120 篇开发引言的原文指纹，从分组的匿名四维分数重建六条参考线，包括逐维均值、总分直方图及分位数，并与指定冻结版本完整比较。

```sh
python evaluation/calibration/recompute.py publication_review/standards/v1/reference_profiles.json
```

`calibration/grades.json.gz` 包含逐篇四项分数、分母、缺测计数和汇总来源指纹。拥有原始计费回执和研究检出（`c5cece92e2ddd1c73f823cb6eac4a5f9d8fbc7fc`）的维护者可以用原件再生成。私有原答和密钥由资料持有人保管。只有明确选择 `submit-dev` 才会提交新的付费请求。

```sh
python evaluation/calibration/study.py aggregate \
  --research-root /path/to/research-checkout --cache /path/to/measured-cache \
  --output /tmp/reference_profiles.json --export-grades /tmp/grades.json.gz
```

## 下一版标准

为新一轮研究建立单独目录，登记量表、读者、样本和缺测处理，然后在新留出稿上评测。标准定稿时导出新的版本目录，记录各资产指纹，并显式升级产品所用版本。冻结的 V1 包和已签时预测继续按原版本复算。[产品 V1 资产清单](../publication_review/standards/v1/manifest.json)

## 样板与历史

在产品已安装的环境，从仓库根目录运行 `python examples/publication_review/reproduce.py /tmp/author-reports`，即可从三份已核验 JSON 重绘并核对九个文件。完整原件重放的旧工具及说明保存在 Git 归档。归档包含清理前主干及其全部祖先提交。[Git 归档快照](https://github.com/HaloWorld/intro-metrics-benchmark/tree/b81ac28c4f40f3ee981146215a6865e8e6483604)
