# Introduction-only confirmation study

This closed study tested the frozen v1.2.0 introduction reader on 200 historical initial submissions. It compared two independent groups of four reads per paper. The 600-paper permanent full-text holdout is a separate, sealed cohort. The [published evidence](../../docs/evidence.md#independent-confirmation-on-200-manuscripts) gives the results.

## Offline replay

Provide the original private study files under `local/heldout-k4-confirmation/` in the [historical replay environment](../reliability_audit/README.md#historical-replay-environment). The following commands test the implementation, reproduce the dry run and analyze saved reads.

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=local/reliability-audit-v1/deps
.venv/bin/python -m pytest -q -p no:cacheprovider evaluation/heldout_k4_confirmation/test_confirmation.py
.venv/bin/python -m evaluation.heldout_k4_confirmation --dry-run
.venv/bin/python -m evaluation.heldout_k4_confirmation --analyze
```

## Enrollment and execution

The reader matched each paper's blind ID, edition, source SHA-256 and distinct manuscript identity. It checked the ID prefix before decoding an introduction from the shared stream, then called `source.prepare(..., "intro", anonymity="author")`. The protocol retained papers with redaction-risk blocks and stopped the whole study if more than 20 papers had them. Each grading request contained the anonymous numbered introduction and the frozen V1 standard.

Registration locked the roster, per-slot request hashes and cost allowances, analysis code, product standard and numerical decision gates. The historical paid `--submit` mode reserved all four batches of each wave together. Content hashes and unique slot IDs allowed an interrupted run to resume. Wave B required sealed Wave A receipts, verified scores and a reconciled amount that, together with the full B reservation, was at most $60. Unresolved charges retained their reservation.

The early-review join opened only after all eight reads were registered and sealed. Both review sources were filtered to the 200 IDs before checking review ID, version time, source and text fingerprint. Ratings at or after the first author reply and unverifiable records were counted as exclusions. The product's `intro_result` and `rubric.accepts` validated quotes and format. A repeated response ID invalidated all affected slots for that paper across eight rounds, including its first appearance. Charges remained in the ledger.

## Registered analysis

- **Sampling and error.** Resample papers 10,000 times within edition × original decision tier, seed 20261211. Keep both groups, all votes, labels and costs for a paper together. Report percentile 95% intervals and valid draws. With Δ the difference between group means, SEM = √(mean(Δ²)/2), MPAD = mean(abs(Δ)) and the approximate 95% single-paper half-width is 1.96 × SEM. ICC is the one-way random-effects ICC(1,1) of the independent group means. Jumps of ≥0.5 and ≥1 include equality. The one-sided 95% Clopper–Pearson upper bound is separate from the bootstrap. Bound unknown outcomes over both endpoints, including a jump bound where every missing pair jumps. Use the attainable range where the observations give no tighter bound.
- **One to four reads.** K=1, 2 and 3 require all scheduled reads. K=4 uses ≥3/4, with a 4/4 sensitivity analysis. Average totals and dimensions separately. Count unrounded dimension means below 2 to report zero, one, or at least two revision priorities. The representative round minimizes the sum of absolute deviations from the four means, breaking ties by earliest round. It supplies the evidence for the displayed means. Report each dimension's range ≥1 and crossings of the boundary from <2 to ≥2, plus the range of the total.
- **External agreement.** Accept–reject comparisons include all acceptance tiers. Oral–Poster uses only those two tiers. Count within-edition pairs equally and ties as half. K=1 averages the eight single-round metrics equally. For K=3/4, report groups A and B and their equal-weight mean. Compare each group with each single round on common valid papers before averaging. Pair K4−K3 within group, and also report B−A. List point-estimate denominators, full missing-pair bounds and bounds filling only recognition abstentions. Use verified early means, standardize within edition and recompute tied midranks in each bootstrap draw for Spearman. A constant within-edition variable standardizes to zero. Report critical-gap gradients separately by edition and group, disclosing editions with only accepts.
- **Contribution types and clusters.** Use the registered types. For each group, report linearly interpolated quantiles for the K=4 total and four dimensions. On common scored papers, estimate the residual variance explained by type after controlling for edition × tier, then also for carrier. Use 499 within-stratum Freedman–Lane permutations. Assign papers to the nearest of five fixed EDA centers using the original four dimension SDs. Describe cluster 3's scores, theory and empirical shares and the frequency of dimension ② alone falling below 2. The confirmation data never determine the centers.
- **Coverage and cost.** Retain all 1,600 slots. Redaction-related quote failures are a subset of schema/quote failures. Report per-slot and per-paper denominators. A paper may have several causes. Price all billed responses from receipt usage, including invalid ones. Sync cost uses the same usage at Sync rates. Average the eight single rounds for K=1 cost and the two independent groups for K=3/4.
- **Decision.** Using ≥3/4, require (1) error half-width <0.5 and SEM <0.255, or a one-sided exact 95% upper bound ≤3% on jumps ≥1, (2) the upper end of the two-sided 95% interval for revision-priority flips <6%, (3) the lower 95% bound on mean K=4 within-edition accept–reject AUC >0.5 and its paired point difference from K=1 ≥0, and (4) availability ≥95% in each group. A **Go** verdict required all four gates. A missed gate produced **Conditional Go**, with its consequence reported. Each endpoint retained its registered denominator.
