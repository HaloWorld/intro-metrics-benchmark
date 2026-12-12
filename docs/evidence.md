# Evidence for the scores

The released introduction score helps authors locate writing and evidence gaps. Its strongest result is improved repeatability on a single paper. The experimental full-text score has a different scale, reader protocol and development population. The tables below identify the population behind each comparison. [Evaluation methodology](methodology.md)

## Four independent introduction reads

Frozen V1 scores the advance over the closest prior work, the mechanism that addresses a limitation, the fit between the claim and its evidence, and the importance and impact of the advance. Each ranges from 0 to 4 in half-point steps. A half point requires an explanation of what exceeds the lower grade and what is still missing for the higher grade. Claim support requires a passage defining scope and a corresponding result.

In v1.2.0 at least three of four independent reads must be valid. The total is the mean of their equal-weight four-dimension sums, out of 16. The round closest to the four-dimensional mean supplies the claim, quotes and revision advice. A tie selects the earlier round. [Frozen V1 rubric](../prebuttal/standards/v1/rubric.md)

### Independent confirmation on 200 manuscripts

Two separate groups of four reads, A and B, scored each of 200 anonymous initial conference submissions. Group A returned scores for 182 papers, group B for 177, and both groups for 176. This historical introduction confirmation cohort is separate from the 600-paper full-text vault.

| Measurement | Result |
| --- | --- |
| Single-paper 95% error half-width | 1.09 points for one read, 0.47 for a four-read mean |
| Absolute difference of at least one point | 26.2% for single reads, 1.7% for independent four-read means |
| Revision category changed between A and B | 25/176 (14.2%, 95% interval 9.3%–19.3%) |
| Same-edition accept vs reject | AUC 0.644 (95% interval 0.509–0.769) |
| Same-edition Oral vs Poster | AUC 0.430 |
| Agreement with early human mean ratings | Within-edition Pearson −0.011 and Spearman −0.014 (Spearman 95% interval −0.160 to 0.136) |

A dimension raises a boundary flag when it straddles 2 or its valid scores span at least 1 point. About half the papers in each group triggered at least one flag. The revision category records whether zero, one or at least two dimension means fall below 2. Read the representative passages before acting on a flag. The accept–reject interval lay above chance, while the Oral–Poster comparison and agreement with human means did not support finer ranking. Strong experiments, valid derivations and external novelty require evidence beyond the introduction. [Confirmation protocol and analysis](../evaluation/heldout_k4_confirmation/README.md)

The technical audit counts selections actually checked in each round and identifies failed rounds. An entire numbered introduction block remains citable if it is verbatim, unique and has substantive text after removing `[URL]` or `[redacted]`. Free quotations used to extract claims or verify the body, including any extensions, must avoid those markers.

## Historical tier discrimination

Benchmark V1 asks whether two papers from different tiers of the same edition are ordered correctly. A correct order earns 1 and a tie earns 0.5. Each row uses the papers valid for all three readers. The ICLR row retains the cohort label from the Chinese v1.2.0 report (252 papers).

| Edition and common sample | Four-dimension rubric | Direct introduction read | Early human reviews |
| --- | ---: | ---: | ---: |
| ICLR 2026，252 篇 | 60.8% | 66.0% | 82.3% |
| NeurIPS 2021, 67 papers | 67.4% | 65.1% | 84.0% |

At ICLR the rubric minus the direct read was −5.2 percentage points (95% interval −12.2 to +1.7). The corresponding NeurIPS interval also crossed zero. These results do not establish parity with direct reading. Human reviewers could read the full paper and contributed to the decisions. The historical benchmark used Astra at high reasoning effort. The product uses Sol at medium effort. These pairwise rates describe the registered reader and population and do not give an individual paper an acceptance probability. [Benchmark V1 results and original answers](../evaluation/benchmark_v1/reports/reviewer_criteria/formal/report.md)

## Checks on the product reader

On 111 common, valid, anonymous historical manuscripts, there were 420 comparable within-edition accept–reject pairs. The Sol reader ordered 72.3% correctly with the numbered four-part introduction rubric, 71.2% with a direct full-text read, 66.9% with a direct introduction read and 65.4% with the sum of four body-risk axes. The endpoint here is the accept–reject decision. The preceding table uses presentation tiers.

On a separate sample, an independent model judged 174/192 introduction assessments and 170/191 body-risk findings to be supported by the cited passage. An exact string match identifies the evidence. Whether that evidence warrants the interpretation requires a separate judgment. The Chinese revision advice in the three display examples was edited from verified original answers. [Frozen product validation data](../prebuttal/standards/v1/validation.json)

## Reference groups in the report

The historical product-reader reference comprises 254 accepted papers and 78 rejected papers. The report shows per-dimension means and, among accepted papers, counts strictly below the current score and tied with it. The 90th percentile of total score was 9.5/16. A second development reference submitted 30 published papers in each of four CCF categories. A, B, C and outside the list had 27, 29, 29 and 28 valid papers, respectively. Venue, year, availability, reader settings and missing scores all affect these distributions. [Reference calibration and replay](../evaluation/README.md#reference-calibration)

Body checks independently report risks and conditions to verify. The report records missing bodies, attachments or receipts and the reason. Locations refer to the extracted, anonymized and numbered text. Authors should check the interpretation, derivation and experimental conclusion against the paper.

## Full-text development

Stage 1B Arm B scored 99/100 ICLR 2023 papers in one carrier format. Its seven-dimension mean had ρ_mean 0.335, ρ_one 0.212 and accept–reject AUC 0.676. On that cohort the human split-half and pairwise references were 0.222 and 0.143, and single-human AUC was 0.746. Agreement on the separate native-PDF companion was much lower (16/17 scored, ρ_mean −0.089). The permanent 600-paper test set remains sealed. [Full-text results, intervals, repeats and costs](../evaluation/fulltext_ruler/README.md)
