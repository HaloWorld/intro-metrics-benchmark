# Prebuttal

Prebuttal helps authors check a manuscript before submission. It scores the introduction, checks promises against the body, and shows the passages behind each judgment. Earlier versions used the names `intro-metrics-benchmark` and `publication-review`.

**[How we design and test an evaluation](docs/methodology.md) · [Measured performance and limits](docs/evidence.md)**

| Track | What is available |
| --- | --- |
| Released author tool, v1.2.0 | Four independent introduction reads produce a score out of 16. An optional body check flags risks. The CLI progress messages, report interface and frozen V1 rubric are in Chinese. |
| Full-text evaluation research | The frozen development candidate reads selected introduction claims, the anonymous body and figures. It scored 99 of 100 main-cohort papers, with Spearman ρ = 0.335 against the human mean. The separate 600-paper test set remains sealed. [Development comparisons](evaluation/fulltext_ruler/README.md) |

The four introduction dimensions measure the advance over the closest prior work, how the mechanism addresses a limitation, how the evidence supports the claim, and the importance and potential impact of the advance. Each read assigns 0–4 points per dimension in 0.5-point steps. A paper needs at least three valid reads out of four to receive a mean score. Body checks cover robustness across settings and ablations, rigor of the derivation or design, fairness and hidden cost of comparisons, and evidence for the stated promises. Body findings and missing body evidence leave the introduction score intact. [36-second report demo with citations, reference groups and rubric](https://github.com/user-attachments/assets/03619e20-3e0e-4500-9abd-d469bc378023)

### How to use the score

On 200 independent confirmation manuscripts, averaging four introduction reads reduced the estimated 95% error half-width for a single paper from 1.09 to 0.47 points. Single reads differed by at least one point in 26.2% of cases. Between independent four-read means, this fell to 1.7%. About half of the papers still triggered a dimension-level boundary flag. The three-way revision recommendation, based on the number of dimensions below 2, changed for 14.2% of paired papers.

Within an edition, the score ranked an accept above a reject in 64.4% of comparable pairs, including half credit for ties. The Oral–Poster figure was 43.0%. Agreement with early human mean ratings was close to zero (Pearson −0.011, Spearman −0.014). Use a flagged passage to decide what to revise. An introduction alone cannot establish experimental strength, validity of a derivation or novelty against external work. The score is unsuitable for predicting acceptance or replacing full-paper review. [Evidence and denominators](docs/evidence.md)

## Installation and first run

Use Python 3.10 or later. Live reads require an `OPENAI_API_KEY` with access to `gpt-6.2-sol`. Set it in the environment or in a `.env` file in the working directory. The environment takes precedence. The offline example reports open without a key.

For the v1.2.0 wheel, run `python -m pip install prebuttal-1.2.0-py3-none-any.whl` in the download directory. To install from source, run the following in the repository root. [Releases and downloads](https://github.com/HaloWorld/prebuttal/releases)

```sh
python -m pip install .
prebuttal --version
```

```sh
prebuttal paper.pdf
prebuttal paper.pdf -o my-review
prebuttal intro.txt --intro-only
prebuttal arXiv:1706.03762v7
prebuttal 'https://openreview.net/forum?id=Bkg6RiCqY7' --out openreview-review
```

### CLI options

| Argument | Default | Effect |
| --- | --- | --- |
| `manuscript` | Required | Path, URL, identifier or text of one introduction. |
| `--intro-only` | Off | Score the introduction and skip the body check. The CLI otherwise runs both. |
| `-q`, `--quiet` | Off | Hide progress. The report path, reasons for missing results and errors are still printed. |
| `-o OUT`, `--out OUT` | `prebuttal-report` | Write the three report files to this directory. |
| `--version` | | Print the installed version and exit. |
| `-h`, `--help` | | Print help and exit. |

An interactive terminal shows the active step in cyan. Each finished step has its elapsed time and a green ✓ for completion, yellow ! for missing or interrupted work, or red × for failure. Set `NO_COLOR=1` to disable colors. Redirecting standard error gives one line per step. Standard output contains the HTML report path.

Downloads and reader receipts go to the user's system cache. Set `PREBUTTAL_CACHE` to choose another directory. The older `PUBLICATION_REVIEW_CACHE` name is also supported. A legacy single-read receipt can fill round 1. Only missing rounds are requested. Four cached receipts reproduce the mean and quotations offline. A fresh independent reading may give a different score.

### Reports and exit codes

| File | Use |
| --- | --- |
| `report.html` | Open locally to inspect quotes, switch reference groups and expand the rubric. |
| `report.md` | Review the text in an editor or share revision notes with coauthors. |
| `report.json` | Read scores, risks, quote locations and billing evidence from a script. |

The six required top-level fields are `schema_version`, `mode`, `source_id`, `intro`, `body` and `quality`. They identify the contract version, reading mode and numbered introduction, then store the four introduction dimensions and total, body findings, and the input, citation and billing audits. A missing `intro.total` is `null`. Body status is `ready`, `withheld` or `not_requested`. Reports from v1.1.0 also carry `generated_at`, and a text citation can carry up to 400 characters of context. Older reports can still be opened and rendered. [Example JSON](examples/prebuttal/6a0e7009/report.json) · [Report schema](prebuttal/standards/v1/report.schema.json)

In v1.2.0, `intro.aggregation` records the valid count, round totals and representative round. The round closest to the four-dimensional mean supplies the claim, quotations and revision advice. The report shows per-round scores for a dimension if valid reads straddle 2 (one below 2 and one at least 2) or span at least one point.

Each selected introduction passage must match the numbered text verbatim and uniquely. A whole introduction block may contain `[URL]` or `[redacted]` if substantive text remains after removing the marker. Free quotations for claim selection or body checks, including any added context, must avoid those markers. The technical audit records location checks and failures by round.

When a word-count split creates a repeated sentence ending, the tool rejoins it to the preceding passage. A cached review that selected both pieces can recover the continuous quote on rerun. Selecting only the repeated fragment still gives a missing result.

If a body quotation occurs once in the cited paragraph and also occurs elsewhere, the tool can extend it with adjacent text from that paragraph and recheck uniqueness locally at no extra model cost. The audit retains the original quote and duplicate locations. For any remaining failure, the terminal and report show the quote, block identifier and reason, including an absent match, multiple matches in the block or identical context across blocks. If the block contains an alternative passage, rerunning the same full-review command can reuse the review and request at most one additional citation reselection. A missing block, an abstention on reselection or a failed recheck leaves the body result withheld.

Exit code `0` means all requested modules completed, `1` means a report was saved with a missing module, and `2` means input, download or output failed. The terminal and report identify the reason.

| Offline example from an earlier single read | Introduction score | Files (download HTML to open locally) |
| --- | ---: | --- |
| Low-rank learning | 6.5 / 16 | [HTML](examples/prebuttal/cebdba6c/report.html) · [Markdown](examples/prebuttal/cebdba6c/report.md) |
| Local Bayesian optimization | 8.5 / 16 | [HTML](examples/prebuttal/6739e450/report.html) · [Markdown](examples/prebuttal/6739e450/report.md) |
| Theoretical lower bound | 10.5 / 16 | [HTML](examples/prebuttal/6a0e7009/report.html) · [Markdown](examples/prebuttal/6a0e7009/report.md) |

## Manuscript inputs

- **PDF and links.** Supply a local PDF with a text layer, an old- or new-style arXiv ID with an optional version, an OpenReview forum/PDF URL or `openreview:ID`, or a direct HTTP(S) document URL. OpenReview may return 403 on networks that require login or human verification. In that case, download the PDF you are authorized to access and pass its local path.
- **LaTeX.** Both the v1.2.0 wheel and the source installation accept `prebuttal main.tex` or `review("main.tex", mode="full")`. Mark the introduction in UTF-8 source with `\section{Introduction}` or `\section{引言}`. Pass the main file of a split project. The tool follows in-project `\input` and `\include` directives in order and needs no TeX compiler.
- **Text, Markdown and JSON.** A plain introduction needs no heading when passed to `prebuttal intro.txt --intro-only`. Use an English or Chinese introduction heading and identifiable body sections in a full Markdown paper. A theory paper may keep its own headings if its result statements, proofs and conclusions are recognizable. For JSON, use the fields in the Python example below.
- **Extraction and masking.** A PDF must expose the introduction and the following section. Apply OCR to scans first. Check columns, equations, tables, embedded images and attachments against the original, or supply corrected Markdown or JSON. Limits are 48 MiB per document and 300 pages per PDF. Author masking excludes front matter, acknowledgments and the bibliography, and masks recognizable email addresses, project links and known identities. Indirect self-citations can still identify a paper. Supply `front`, `known_identities` and `own_urls` in JSON to assist screening.

Relative TeX paths resolve first against the main file's directory, then against the including file's directory. Missing files, cycles and paths outside the project produce errors. Expansion is capped at 48 MiB, 256 file reads and 32 inclusion levels. Citations refer to extracted, masked, numbered text. Equations retain TeX notation. Supply a compiled PDF when interpretation relies on custom macros, conditional compilation or images.

## Time and cost

Both transports use `gpt-6.2-sol` with medium reasoning. An initial full review takes up to **six requests**. The default synchronous transport starts four introduction reads in parallel with claim selection. The body check starts after the claims have been verified. Elapsed time follows the slower of the two paths. Batch groups uncached introduction rounds in one batch and uses two further batches for claim selection and the body check.

On the 200-paper introduction confirmation set, four reads averaged **$0.037 per paper on Batch**, or **$0.074 at synchronous rates** for the same usage. A full review adds the measured cost of claims and body verification. A complete cache supports offline replay. An explicit body-citation reselection is billed separately. Length, output tokens and queue time affect cost and latency. Keep the cache in your user directory because it may contain downloads and receipts. [Model pricing](https://developers.openai.com/api/docs/models/gpt-6.2-sol) · [Batch processing window](https://platform.openai.com/docs/guides/batch)

## Python API

`review()` defaults to `mode="intro"`. Use `mode="full"` for the body check, `anonymity="strict"` for strict double-blind screening and `transport="batch"` for Batch. Use `offline=True` to replay local or cached inputs and receipts. Set `cache` to select a cache directory for one call.

```python
from prebuttal import review, save

report = review("paper.pdf", mode="full")
save(report, "my-review")
print(report["intro"]["total"])  # None when missing

# Pass a dictionary when the manuscript is already structured.
report = review(
    {
        "introduction": intro_text,
        "paper_type": "empirical",
        "body": [
            {"section": "Methods", "text": method_text},
            {"section": "Results", "text": result_text},
            {"section": "Discussion", "text": discussion_text},
        ],
    },
    mode="full",
    anonymity="strict",
    transport="batch",
)
```

`review()` accepts a path, link, ID, introduction text or manuscript dictionary. Optional `paper_type` values are `method`, `theory`, `resource`, `empirical` and `unknown`. Import `validate` from `prebuttal` to check a report. `SCHEMA_PATH` locates the installed schema.

## Repository map

| Entry | Contents |
| --- | --- |
| [Author tool](prebuttal/) | Installable CLI and Python package. [Frozen V1 rubric, reference data and contract manifest](prebuttal/standards/v1/manifest.json) |
| [Evaluation index](evaluation/README.md) | Benchmark V1, reference calibration, the sealed first 512 ICLR 2027 predictions, the closed introduction studies and full-text development. |
| [Pre-V1 research archive](https://github.com/HaloWorld/prebuttal/tree/b81ac28c4f40f3ee981146215a6865e8e6483604) | The `archive/pre-v1-research` tag preserves the repository and commit history before the product split. |
