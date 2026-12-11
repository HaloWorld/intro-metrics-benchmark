# Introduction checklist pilot

This closed v1.2.0-line study (introduction Stage 2A) compared frozen V1 with a 16-item checklist on 60 development papers. It measured score spread, two-read repeatability, group discrimination, missingness and cost. Inputs come from the Stage 1 roster, sealed development texts and verified receipts. Original introductions, registration, receipts, ledger and reports belong in `local/rubric-v2-stage2a/`. [Historical replay environment](../reliability_audit/README.md#historical-replay-environment)

## Offline replay

Run the tests, dry run and saved-read analysis from the repository root using the offline dependencies.

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=local/reliability-audit-v1/deps
.venv/bin/python -m pytest -q -p no:cacheprovider evaluation/rubric_v2_pilot/test_pilot.py
.venv/bin/python -m evaluation.rubric_v2_pilot --dry-run
.venv/bin/python -m evaluation.rubric_v2_pilot --analyze
```

## Sampling and execution

Sort candidate IDs, shuffle with seed 20261210 and fill the quotas in rotation, balancing contribution type first and carrier second. Selection used only ID, edition, tier, contribution type and carrier. Retain recognized, missing and redaction-marked papers. V1 supplied existing r1 and r2 receipts. Both V2 requests use Stage 1's serialized `introduction` blocks and the same developer instructions. Identity, group, scores and round number stay out of the model text.

Historical paid `--submit` reserved both rounds together and sent them via the product's Batch transport. Independent request IDs distinguish rounds even when the bodies hash identically. Duplicate response IDs invalidate every affected slot. Reconcile usage for valid and failed responses, reserve unknown bills and resume using the original batch identity. Expected cost used the offline tokenizer and 2,200 output tokens. The conservative reservation used UTF-8 bytes plus 512, the highest applicable input rate and 5,000 output tokens. The hard cap was $10.

## Checklist and quote verification

The reader records the claim, scope qualifiers, then 16 facts across four dimensions. It supplies a Boolean, sentence IDs and factual support. Code calculates all scores and both floor definitions. A strict object schema and local conditional checks enforce consistency between a Boolean and its number of IDs. IDs must be unique inside a list. One passage may support several items. The validator uses the product's `Evidence.locate` on all cited positive items, negative items and scope qualifiers, checking the literal full block and uniqueness across blocks. A failure makes that paper-round missing. Report redaction-related quote failures separately. Locating the cited passage is deterministic. Judging whether it substantiates a fact still requires a reader.

## Registered analysis and decision

- Use 10,000 paired paper bootstraps in eight strata (ICLR edition × decision and four CCF tiers). Keep both versions and both reads of each paper together. Reuse the same weights, report percentile intervals, scored counts and missing-data bounds.
- For each item, average available reads within paper and weight papers equally. Flips require both reads. Compare mean item pass rates for accepts vs rejects and higher vs lower CCF groups. Item AUC averages the independent within-edition round estimates. Rate bounds retain both slots for every enrolled paper.
- Primary distribution, repeatability and discrimination comparisons require all four scores. Give each of a paper's two scores half weight. Report population SD, discrete empirical IQR and histograms. Normalize Shannon entropy by the logarithm of the number of legal grades, and also use a common half-point grid to assess the effect of scale length. Compare crowding and raw total variability against V1 on these 60 papers. Earlier 67% and 87.5% results are contextual only.
- For paired total differences Δ, SEM = √(mean(Δ²)/2). The one-way random-effects between-paper SD is √max(0, (MS_between−MS_within)/2). Retain negative ICC(1,1) estimates. A zero between-paper estimate makes the noise ratio undefined. Report dimension offsets among all retest pairs and among equal-total retests.
- For accept–reject AUC pool within-edition pairs, and for ordinal CCF AUC pool all distinct-tier pairs. Give ties half credit and report their share. The primary metric averages the two independent single-read AUCs. Subtract paired estimates within each bootstrap draw and also report round-specific results and the two-read mean. The 20 CCF papers are exploratory. Missing pairs contribute 0 or 1 in conservative bounds, using the same pairs for a difference. Report attainable ranges or unbounded endpoints for nonlinear measures. Report per-slot missingness and the share of papers with both reads. Sync dollars price the observed Batch usage at Sync rates.
- **Pass** requires all four registered gates. Dimension ④ modal share must be <65%. Stability requires nondecreasing ICC and a lower noise ratio, or a two-sided 95% upper bound below zero for the designated floor-flip difference. For accept–reject AUC, compare only V2 total with V1 total, without selecting a favorable subscore. A missing-rate difference with lower 95% bound above zero yields **Iterate**. With a small sample, failure to detect extra missingness cannot establish equivalence. The [registered decision file](decision.json) specifies cutoffs, alternative AUC gates and floor definitions. The batch's `decision-choice.json` records the chosen primary rule. Where priority was unspecified, report all alternatives and whether their verdicts agree.
