# Exploratory analysis of introduction scores

This closed study of the v1.2.0 introduction-only reader examined score distributions, repeatability and agreement with early reviewers. The interactive appendix covers 320 registered development papers. Its filters select papers by sample, tier, contribution type, carrier, joint cluster and blind ID. Filtering changes the scatter points. The fitted curves and cluster centers retain the populations given in their captions.

## Offline replay

Run from the repository root with Python 3.12 and NumPy 2.3.4 from the read-only `local/reliability-audit-v1/deps` directory. The case notes and ten-read score summary belong under `local/archive-research-pr1/inputs/`. [Historical replay environment](../reliability_audit/README.md#historical-replay-environment)

~~~sh
.venv/bin/python -B -m evaluation.eda_report
.venv/bin/python -B -m unittest evaluation.eda_report.test_eda -v
~~~

The command writes a self-contained `report.html`, `report.md`, 15 standalone SVG figures in `figures/`, and `checks.json` under the ignored `local/eda-report/`. These files can be opened locally. The HTML embeds its figures, styles and scripts.

## Inputs and analysis

- The [input guard](guard.py) lists eligible files and blocks sockets, external subprocesses and writes outside the output directory. Costs in the ledger belong to the original experiment.
- The 200 registered screen IDs are the allowlist. Both layouts of the shared early-review stream expose the ID at a record boundary, so the reader checks it before decoding the full line. It applies the same filter to the separate numeric-rating stream. A record must match on paper, edition, review ID, revision time, source and text fingerprint.
- V1 supplied 840 free-grading slots on 320 papers. The second stage embeds copies of first-stage slots, counted once. Analyses average within paper. Averaging the raw round totals directly preserves ties and boundaries. The V1–V2 rank comparison uses the same first two reads of each paper and requires all four scores. Individual tables state their denominators.
- Reservations expressed by V1 and the locations of V2 failures come from the respective group receipts. Request ID, response ID and validated score must agree across receipt levels. The 445 frozen reference records enter historical group comparisons only.
- Clustering, out-of-fold comparisons, permutations, bootstrap and display jitter use seed 20261210. NumPy implements Ward clustering, K-means++, PCA, Phi and tie-aware AUC. The private report lists denominators and missing-data bounds. Its input manifest records slots, papers, cases, figures and fingerprints. The joint fingerprint of the two review streams covers only the 594 admitted and verified records. Case interpretations apply to that receipt version.
- The [offline tests](test_eda.py) cover filtering before decoding, path boundaries, ties, inclusive crowding bands, constant PCA columns, clustering, missing-pair AUC bounds, conservation of transition counts and receipt pairing.

## Browser verification

The [browser check](verify_browser.cjs) copies the HTML to a temporary directory and opens it in a private, offline headless Chromium context. It tests all 15 figures, text overflow, linked filters and points, zoom, expandable cases and mobile layout. It closes its browser and removes the copy on exit. With Playwright and Chromium already installed, run either command below.

~~~sh
node evaluation/eda_report/verify_browser.cjs
~~~

~~~sh
NODE_PATH="/path/to/node_modules" \
EDA_CHROMIUM_PATH="/path/to/chrome-headless-shell" \
node evaluation/eda_report/verify_browser.cjs
~~~

## Source files

| Files | Responsibility |
| --- | --- |
| `data.py`, `guard.py` | Select eligible inputs, filter by ID and join original reviews. |
| `stats.py`, `analysis.py` | Define samples and numerical methods, select clusters and cases, calibrate and measure repeatability. |
| `svg.py`, `figures.py` | Render the Chinese-language figures, points and captions. |
| `sections.py`, `cases.py` | Build tables and interpret the private review passages and reader reservations. |
| `document.py`, `__main__.py` | Generate both reports and check outputs. |
