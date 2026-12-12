# Full-Text Objective Paper Evaluation Ruler

**Stage 1B Arm B is the frozen development protocol.** It uses `gpt-6.2-sol` at medium reasoning effort. A first pass selects claims from the anonymous introduction. A second pass reads the numbered body, appendices and original figures. It generates seven balanced dimension scores and an overall score before completing four risk checks. The primary score is the untrained mean of the seven dimensions. Across the 117 first reads, the two passes together cost **$0.063 per paper** on Batch.

All results below are from development. The separate **600-paper permanent test set remains unopened**. The archive contains research code, synthetic test fixtures and aggregate results. Manuscripts, human reviews, identity joins, case notes, literature cards, requests and receipts stay in the Git-ignored `local/` directory.

The [evaluation methodology](../../docs/methodology.md) explains how to interpret these comparisons. The [product evidence](../../docs/evidence.md) covers the released introduction score.

## Cohorts and human reference

The main cohort contains 100 ICLR 2023 submissions in the same initial Markdown/TeX format (`initial_md_tex`). The 50 accepted and 50 rejected papers have exactly the same contribution-type distribution. Each group contains 36 method, 8 theory, 5 empirical and 1 resource paper. Every paper has at least two version-bound early human ratings. The independent native-PDF cohort contains 17 papers, four from ICLR 2023 and 13 from ICLR 2025. The repeatability sample contains 40 main-cohort papers, stratified by decision and type, with 20 accepts and 20 rejects. Each received two independent reads.

On the main cohort, human split-half Spearman correlation was **0.222** and the pairwise single-reviewer correlation was **0.143**. A single reviewer distinguished accepts from rejects with **AUC 0.746**. The mean across reviewers reached **0.923**. These references use different numbers of judgments per paper.

## Development stages and spend

| Stage | Work completed | Receipt-based Batch spend (USD) |
| --- | --- | ---: |
| 0 | Replayed historical evidence. 143 papers passed the full-text gate, 121 also had at least two version-bound ratings. Historical scoring arms shared 111 scored papers. | 0.00 |
| 1A | Locked the 100 + 17 cohorts and 40 repeats. Froze 926 pre-cutoff literature cards for 117 papers. | 0.00 |
| 1B | Compared four full-text arms and an introduction control. All 902 requests had usage receipts, including claim selection and repeats. | 36.33034085 |
| 2A | Scanned 3,224,635 arXiv records. Two batches of 117 requests produced 340 direct-prior cards for 107 papers. Ten had zero cards. | 1.15228225 |
| 2B | Compared a risk-first rubric with and without the new cards. Completed 314 requests, including repeats. | 18.16816825 |
| 2C | Repeated Stage 1B Arm B at high reasoning effort. Completed 157 requests using the original claim selections. | 9.86864475 |
| **Total** | **Development through Stage 2C** | **65.52** |

The total sums unrounded provider usage charges ($65.51943610). Costs belong to stages. Shared claims and historical controls contribute to the bill only once.

## Main-cohort comparison

All full-text rows use the first-read seven-dimension mean. The two Spearman columns compare it with the human mean and with an individual human review. AUC compares accepted and rejected papers within the edition. Scores use available papers. Repeat pairs use the common scored subset of the 40 locked papers. MPAD is the mean absolute score change on the 1–10 scale. A jump is an absolute change of at least one point. Quote precision is the fraction of first-read body quotations that match exactly once inside their cited block, using the original text.

| Stage and arm | Scored / 100 | ρ_mean | ρ_one | AUC | Repeat pairs | MPAD | Jump ≥1 | Exact quotes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1B V1 · introduction control | 0 | — | — | — | — | — | — | — |
| 1B A · body and figures | 97 | 0.294 | 0.189 | 0.683 | 40 | 0.143 | 0.0% | 99.4% |
| **1B B · claims and body, medium** | **99** | **0.335** | **0.212** | **0.676** | **40** | **0.161** | **0.0%** | **99.1%** |
| 1B C · body and broad prior cards | 94 | 0.259 | 0.174 | 0.642 | 39 | 0.147 | 0.0% | 99.6% |
| 1B D · claims, body and broad cards | 97 | 0.290 | 0.188 | 0.678 | 40 | 0.125 | 0.0% | 99.0% |
| 2B B2 · risk-first scoring | 85 | 0.284 | 0.180 | 0.636 | 36 | 0.135 | 0.0% | 99.0% |
| 2B D2 · risk-first with direct priors | 87 | 0.205 | 0.137 | 0.632 | 37 | 0.124 | 0.0% | 99.2% |
| 2C B-high · original B at high effort | 98 | 0.288 | 0.192 | 0.672 | 40 | 0.154 | 0.0% | 99.5% |

The formal V1 control required reservations to be generated before scores. Its serialized schema lost that order. Across both cohorts 110 replies failed the order check and seven returned recognition abstentions. Its correlation and AUC are undefined. Stage 0's historical controls used an earlier population. On the 111 common papers its numbered introduction baseline, direct full-text read and body verification yielded ρ_mean of 0.315, 0.149 and 0.094, with AUCs of 0.723, 0.712 and 0.671, respectively.

For the frozen Arm B, the main-cohort 95% intervals were 0.139–0.509 for ρ_mean, 0.088–0.337 for ρ_one and 0.578–0.775 for AUC. The `value_weighted_comp` formula, preregistered for Stage 2C and applied to the saved medium scores, raised development AUC to **0.709**. It gives greater weight to originality, importance and community value and deducts a fixed comparator-risk penalty. The equal mean remains the primary endpoint. Agreement was much lower on native PDFs. Arm B scored 16/17, with ρ_mean −0.089 and within-edition AUC 0.464. On the 13 ICLR 2025 papers these were 0.006 and 0.438.

## What the comparisons settled

- **Broad prior cards.** Human-mean agreement fell when broad keyword cards were added to either Stage 1B reader (A to C and B to D). The loss is consistent with the cards drawing attention away from body evidence. The experiment measured ranking performance.
- **Risk-first ordering and venue language.** Stage 2B moved risks before scores and added explicit top-30% and Oral anchors in the same prompt revision. Relative to B, B2 scored fewer papers and ranked them less well. Negative anchoring is a plausible interpretation. The bundled change cannot isolate an effect of order or wording alone. Recognition rose from 1/100 for B to **11/100 for each of B2 and D2**. Total abstentions were **15/100 for B2** and **13/100 for D2**, including four and two insufficient-evidence replies. Among scored papers, any-major-risk flags fell from 88/99 in B to 35/85 in B2.
- **Precise cards in the scoring pass.** Adding the Stage 2A cards to B2 gave no measurable ranking gain. On 82 common papers, D2 minus B2 was −0.046 for ρ_mean (95% interval −0.115 to 0.034) and −0.011 for AUC (−0.059 to 0.039).
- **Reasoning depth.** High effort increased mean output from 1,436 to 2,838 tokens, mean provider response time from 13.3 to 24.6 seconds, and matched review cost by 12.6%. On 98 common main papers, high minus medium was −0.041 for ρ_mean (−0.115 to 0.029) and −0.001 for AUC (−0.048 to 0.041).
- **A separate prior-work report.** Stage 2A used anonymous problem-specific queries, edition-specific pre-cutoff BM25 and verified arXiv v1 text. The selector could return zero cards. Ten papers received none, 26 received one or two, and 81 received three or four. The stratified audit checked 81 cards from 26 papers and found **zero leaks and zero unresolved checks**. In eight side-by-side case reviews, five yielded concrete task or mechanism matches. One case recovered a theoretical precursor but lost a direct comparator. At **$0.00985 per enrolled paper**, retain this retrieval as an independent report module and keep it outside the frozen scoring pass.

## Offline tests and reproduction

Run from the repository root with the local Python environment. Historical package names predate the rename to `prebuttal`. For Stage 0, expose the original v1.2.0 reader from local Git objects in a temporary directory. The cached research dependencies include NumPy, PyArrow and the tokenizer. Later stages also use their pinned historical source from local Git objects.

```sh
legacy=$(mktemp -d)
git archive v1.2.0 publication_review | tar -x -C "$legacy"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$legacy:$PWD/local/reliability-audit-v1/deps:$PWD/local/history-expand/h5lib${PYTHONPATH:+:$PYTHONPATH}"
py=.venv/bin/python
```

The product tests run with `$py -B -m pytest -q -p no:cacheprovider tests/`. For all six research suites together, use `$py -B -m pytest -q -p no:cacheprovider evaluation/fulltext_ruler/`. The individual entry points are below.

| Stage | Offline test, relative to `evaluation/fulltext_ruler/` | Offline reproduction from the repository root |
| --- | --- | --- |
| 0 | `test_stage0.py` | `bash evaluation/fulltext_ruler/run.sh` |
| 1A | `test_stage1.py` | `$py -B -m evaluation.fulltext_ruler.stage1 replay` |
| 1B | `test_stage1b.py` | `$py -B -m evaluation.fulltext_ruler.stage1b evaluate`, then `$py -B -m evaluation.fulltext_ruler.stage1b report` |
| 2A | `stage2/test_stage2a.py` | `$py -B -m evaluation.fulltext_ruler.stage2.run replay` |
| 2B | `stage2/test_stage2b.py` | `$py -B -m evaluation.fulltext_ruler.stage2.review evaluate` |
| 2C | `stage2/test_stage2c.py` | `$py -B -m evaluation.fulltext_ruler.stage2.depth evaluate` |

Each test file can be passed directly to pytest. Reproduction commands use the matching private snapshot under `local/fulltext-ruler-stage*/`. Run them on a working copy because they write derived evaluations, audits or reports. The case selections are in `local/archive-research-pr1/inputs/`. For one auxiliary Stage 0 engineering comparison, only the original before-view could be matched to a surviving raw report. The other three views replay their frozen Stage 0 measurements. The archived charges and scoring tables come from the original receipts and evaluations.
