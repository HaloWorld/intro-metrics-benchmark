# Targeted introduction-rubric pilot

This closed v1.2.0-line study (introduction Stage 2B-micro) compared a targeted V1.5 wording change with frozen V1 on 60 development papers selected in Stage 2A. It paired the first two original V1 receipts with two independent V1.5 reads. Results live under `local/rubric-v15-pilot/`. The study tested a development adjustment and reserved independent confirmation for a later decision. [Historical replay environment](../reliability_audit/README.md#historical-replay-environment)

## Inputs and requests

Copy the registered Stage 2A `papers.json` and `v1.json` byte for byte. The ICLR 2023 sample had 16 accepts and 16 rejects, ICLR 2025 had four of each, and CCF contributed five in each of four tiers. There were 15 method, 16 theory, 15 empirical and 14 resource papers. Selection did not use rerun disagreement. Quote verification uses the Stage 1 locating text and sentence-end merge map. Reuse EDA's verified early numeric reviews, aligned by screen allowlist and joint fingerprint. Keep the mean and review count only for selected conference papers. Both readers see the same anonymous numbered blocks.

Build the request with product `request_for("v1", ...)`, compare its complete body fingerprint with the Stage 1 registration, then replace the single occurrence of the rubric in the developer prompt. Removing the three additions must reproduce the original text exactly. Preserve dimension ④ and its examples, schema, one to four sentences per dimension, `support_roles`, `half_step_zh`, the 4,000-output-token cap, product model and medium effort. Validate with `intro_result`, `Evidence.locate` and `rubric.accepts`. A duplicate response ID across rounds invalidates both slots and retains their charges.

The ledger reserves both 60-request batches together against an $8 limit. The expected estimate assumes 1,200 output tokens. The conservative estimate uses serialized bytes plus 512, highest applicable input price and full output cap. Historical paid `--submit` required verified originals, frozen definitions and a valid reservation. Resume retrieval using the original server batch IDs.

## Offline replay

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=local/reliability-audit-v1/deps
.venv/bin/python -m pytest -q -p no:cacheprovider evaluation/rubric_v15_pilot/test_pilot.py
.venv/bin/python -m evaluation.rubric_v15_pilot --dry-run
.venv/bin/python -m evaluation.rubric_v15_pilot --analyze
```

## Registered analysis and decision

- **Sample and uncertainty.** Compare scores on papers with all four reads. Report cost and missingness for all 60 papers and 120 slots per version. Use 10,000 paired paper bootstraps, seed 20261210, within eight ICLR edition × decision or CCF tier strata. Reuse weights across rounds, versions and dimensions. Return percentile 95% intervals and valid draws in JSON. Report attainable missing-data bounds, including full parameter ranges for nonlinear measures where needed.
- **Repeatability and boundaries.** SEM = √(mean(Δ²)/2) across two totals. Use one-way ICC(1,1) and noise ratio SEM / estimated between-paper SD. L1 sums absolute differences over four dimensions. Report offsets on all valid repeats and separately on repeats with equal totals. Use the eight EDA boundaries. A long jump counts once at every crossed half-point boundary per paper and dimension. Four registered hotspots were ① 1.5↔2, ① 2↔2.5, ③ 1.5↔2 and ② 1.5↔2. Per round, count exactly zero, one or at least two dimension scores below 2 to classify revision priorities.
- **Contribution type.** Each paper contributes its mean total and mean dimension ② across two rounds. Report both the share of paper means below 2 and the per-round share. Estimate additional type effects given corpus × actual edition × original tier, then also adjust for carrier. Divide the reduction in residual sum of squares by residual sum of squares without type. Use EDA's 499 within-stratum Freedman–Lane permutations, add-one p-value correction and paired bootstrap differences. The original EDA's 12.3% used a different denominator.
- **External outcomes and compression.** Compute AUC per round on common papers and average, giving ties half credit. Compare accepts and rejects within conference edition and all distinct CCF tiers exploratorily. For the critical-gap gradient, weight each paper by its two-round bin frequencies, report accepted and total scoring rounds by bin, and interpret against the sampling quotas. Show four dimension distributions on a half-point grid with normalized nine-bin entropy. A modal share of 80% flags a near constant. For dimension ④, control the remaining dimensions and edition for acceptance. For early-human means, also standardize ratings and dimensions within edition. Use first-two-read means and refit in each bootstrap, reporting partial correlations and extra explained variance.
- **Promotion.** All differences are V1.5−V1. Further held-out testing required fewer hotspot crossings, ΔSEM ≤0 and ΔICC ≥0, a within-edition mean AUC difference ≥−0.02 and a missing-rate difference with lower 95% bound ≤0. Report all three registered hotspot rules (a strictly smaller total, no increase anywhere with at least one decrease, and a decrease at all four). Register the primary interpretation in the batch's `hotspot-choice.json`. If none was selected and verdicts differ, retain the disagreement. These 60 previously used papers cannot supply an independent confirmation.
