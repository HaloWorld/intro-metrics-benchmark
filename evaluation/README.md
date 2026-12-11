# Evaluation studies

The released author tool reads the versioned standards distributed in the package. This directory holds the evidence behind those standards, reference calibration and the independent research programs. Historical studies retain their original reader configurations and denominators. [Methodology and promotion rules](../docs/methodology.md) · [Evidence for the released score](../docs/evidence.md)

| Directory | Purpose and replay entry |
| --- | --- |
| [benchmark_v1](benchmark_v1/reports/reviewer_criteria/formal/reproduce.md) | Signed historical tier benchmarks and prospective ICLR 2027 predictions. Verify with the original programs and relative paths in the packet. |
| [calibration](calibration/) | Rebuild the six packaged reference profiles from the released aggregate inputs. [Recompute script](calibration/recompute.py) |
| [fulltext_ruler](fulltext_ruler/README.md) | Full-text Stages 0–2C. Development cohorts, time-bounded retrieval, paired experiments and the frozen Stage 1B Arm B scoring protocol. The 600-paper test set remains sealed. |
| [eda_report](eda_report/README.md) | Closed introduction study of score distributions, early reviewer agreement, repeatability and individual cases. |
| [heldout_k4_confirmation](heldout_k4_confirmation/README.md) | Closed introduction confirmation on 200 historical submissions, with two independent four-read groups. |
| [reliability_audit](reliability_audit/README.md) | Closed introduction study separating evidence-selection and grading variability. Includes historical replay setup. |
| [revision_pilot](revision_pilot/README.md) | Closed introduction pilot comparing separate scores with order-swapped judgments of revisions. |
| [rubric_v15_pilot](rubric_v15_pilot/README.md) | Closed introduction study of targeted V1.5 grade-boundary changes. |
| [rubric_v2_pilot](rubric_v2_pilot/README.md) | Closed introduction study of a 16-item checklist against frozen V1. |

The two research programs use their own stage numbers. The six closed introduction studies use the v1.2.0 development line. Private manuscripts, case selections and API receipts for those studies and the full-text program stay in ignored local storage.

## Benchmark V1

Start at the repository root. The benchmark uses a separate Python 3.12 environment, OpenSSL and system-trusted CA certificates. After setup the verifier runs offline.

```sh
cd evaluation/benchmark_v1
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python scripts/reviewer_criteria/verify_formal_offline.py
```

The verifier reconstructs 22 files from Git-tracked materials, including historical tier results and the original 128-position and expanded 512-position seals. Verification requires a byte-for-byte match. Files covered by the signed manifest retain their original bytes, language and relative paths. [Registration](benchmark_v1/reports/reviewer_criteria/formal/protocol.md) · [Results](benchmark_v1/reports/reviewer_criteria/formal/report.md) · [Reproduction steps](benchmark_v1/reports/reviewer_criteria/formal/reproduce.md)

### ICLR 2027 after decisions are released

Of the first 512 positions on the frozen roster, 451 have valid predictions from both readers. The first 128 positions are preserved in the expanded packet. Run the following from `evaluation/benchmark_v1`. The first two commands verify the seals at any time. Run the last only after notification and receipt of official decisions with sources and public timestamps.

```sh
.venv/bin/python scripts/reviewer_criteria/seal2027.py verify
.venv/bin/python scripts/reviewer_criteria/seal2027_512.py verify
.venv/bin/python scripts/reviewer_criteria/after_release.py /path/to/official-decisions.jsonl
```

The release-time gate applies before results are public. The default audit covers all 512 positions and reports unpublished outcomes, withdrawals and missing predictions as registered. Each official label row contains `id`, `label`, `source` and a timezone-aware `published_at`. Early human ratings can be imported independently using the reproduction guide. [Sealed population and summary](benchmark_v1/reports/reviewer_criteria/formal/iclr-2027/v1-512/report.md) · [Timestamp record](benchmark_v1/reports/reviewer_criteria/formal/iclr-2027/v1-512/timestamp.json)

## Reference calibration

From the repository root, the Python standard library is sufficient to check the text fingerprints of 120 development introductions, rebuild six reference profiles from grouped anonymous four-dimensional scores, and compare them with the specified frozen release. The comparison covers per-dimension means, total-score histograms and quantiles.

```sh
python evaluation/calibration/recompute.py prebuttal/standards/v1/reference_profiles.json
```

`calibration/grades.json.gz` contains per-paper dimension scores, denominators, missing counts and aggregate provenance hashes. Maintainers with the original billing receipts and research checkout `c5cece92e2ddd1c73f823cb6eac4a5f9d8fbc7fc` can regenerate the export. The data custodian retains private answers and credentials. Only the explicit `submit-dev` action submits new paid requests.

```sh
python evaluation/calibration/study.py aggregate \
  --research-root /path/to/research-checkout --cache /path/to/measured-cache \
  --output /tmp/reference_profiles.json --export-grades /tmp/grades.json.gz
```

## New standards

Register the rubric, reader, cohort, endpoints and missingness rules in an independent study directory before evaluation. A finalized standard gets a new version directory, hashes for each asset and an explicit product version change. Frozen V1 and timestamped predictions retain their original verification path. [Product V1 manifest](../prebuttal/standards/v1/manifest.json)

## Examples and history

With the product installed, run `python examples/prebuttal/reproduce.py /tmp/author-reports` from the repository root to regenerate and check nine files from the three verified example JSON reports. Earlier full replay tools and instructions are in the Git archive, which includes the pre-cleanup main branch and its ancestors. [Historical Git snapshot](https://github.com/HaloWorld/prebuttal/tree/b81ac28c4f40f3ee981146215a6865e8e6483604)
