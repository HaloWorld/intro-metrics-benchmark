# Introduction revision pilot

This closed v1.2.0 study compared two ways to judge a revision. Route A scored each introduction once with frozen V1. Route B read both together, then swapped their order. Two independent domain readers located changed sentences and remaining gaps. The pilot identified failure modes and informed sample-size planning. Replay a completed private batch with `.venv/bin/python -B -m evaluation.revision_pilot.analyze_pilot --work "$batch_dir"`. [Historical replay environment](../reliability_audit/README.md#historical-replay-environment)

## Materials and reader packets

All eight entry points accept `--work`. The default, `local/revision-pilot/`, points to the three-paper smoke archive. Each new batch has its own directory and `manifest.jsonl`. Original texts, keys, ballots, receipts, caches and analyses remain in ignored storage. Give each reader only their own ZIP.

```sh
batch_dir=local/revision-pilot-b1
.venv/bin/python -m evaluation.revision_pilot.prepare_pilot --work "$batch_dir"
.venv/bin/python -m evaluation.revision_pilot.export_blind_pack --work "$batch_dir"
.venv/bin/python -m evaluation.revision_pilot.run_pilot --work "$batch_dir" --dry-run --budget-usd 10
.venv/bin/python -m evaluation.revision_pilot.analyze_pilot --work "$batch_dir" --preview
```

The [manifest template](manifest.template.jsonl) accepts three pair types and one row per independent paper. Use a stable paper ID across revisions, source paths relative to the manifest or absolute paths, and the same format (`tex`, `pdf` or `txt`) for both versions. Supply the TeX main file with its local dependencies. For polish-only controls, `new_source` is the polished version. Readers determine direction for true revisions. Identical controls must match both in file bytes and in the extracted introduction.

The smoke batch contained one of each type. Batch B1 had ten independent papers, comprising one verifiable revision, six substantial wording-only rewrites and three identical controls. Its real revision reused the smoke TeX pair, and the nine controls came from distinct development papers. Five wording controls rewrote the entire text, and one rewrote the opening and closing arguments. Private `sample_review.md`, `provenance.json` and `diffs/` record selection, historical scores, semantic checks and sentence-level differences. Only one B1 pair represents a real revision.

Preparation calls `source.prepare(..., "intro", anonymity="author")` and hashes the original files, anonymized text, ordered blocks and preprocessing code. A screening failure, duplicate paper, shared content fingerprint or conflicting control type stops preparation. The owner also checks paper identity, revision status and provenance. A locally generated seed balances which side receives the revised text to within one paper for real revisions. Randomize order within type and key the participant identifiers. The sole pre-run direction map is `blind_key.json` with mode 0600. Identical inputs reuse it. Preserve a distributed batch intact and register changed inputs or rules in a new batch.

Each ZIP in `blind_packs/` contains anonymous numbered text in `read.md` and a separate `ballot.json`. Save both replies as new files and import them together.

```sh
.venv/bin/python -m evaluation.revision_pilot.import_human --work "$batch_dir" \
  "$batch_dir/returned/reader-1.json" "$batch_dir/returned/reader-2.json"
```

The importer requires two complete ballots from different readers for the same batch and checks sentence IDs and reasons. Agreement on direction sets the direction. If either calls the difference clear, classify it as clear, otherwise slight. Two ties give no change. A win and a tie, or opposing wins, remain disagreements. Report five-category exact agreement and linearly weighted κ from clearly better old to clearly better new. Zero denominator gives null. Save the human reference independently in `human_gold.json`.

## Requests and costs

The historical main run made four Sync requests per paper. Default mode and `--dry-run` inspect the plan. The first registration writes the four slot fingerprints, rules and cost allowances to `request_plan.json`. Historical execution used explicit `--submit`. The two routes can also be invoked via `run_single_diff.py` and `run_pairwise_swap.py`. They share one budget, and their entry points support direct path invocation.

- **Route A.** Use the product `request_for("v1", …)`, `intro_result` and frozen rubric for quotations, half steps and scope roles. Subtract version A from version B. Preserve the four signed dimension differences, their L1 sum of absolute differences, both claims, quotations and reservations.
- **Route B.** Keep the prompt and [strict schema](pairwise.schema.json) fixed while swapping X and Y. Each quote must be verbatim and unique in its version's full introduction. A declared winner without substantive support from both sides is technically missing. Two orders must select the same winner. Conflicts and win–tie pairs are separately marked indistinguishable. A technical failure in either order makes the pair missing. Wording controls expose preferences for style, length and slogans.
- **Independence and receipts.** Use the product model `gpt-6.2-sol` with medium effort. Each paper, route and slot has a separate cache and deduplication ID. Identical texts still require independent response IDs. The private `receipts/` tree stores responses, validation and usage by blind paper, route and slot. Preserve recognition, unavailable material, quote/schema failure and request failure separately. Failed slots stay missing.
- **Ledger.** The initial `request_plan.json` and `budget.json` lock the per-batch cap. B1 used the new default of $10, configurable at registration with `--budget-usd`. The original smoke cap was $50. Both routes and optional follow-up share the locked ledger. Estimate at Sync rates from payload size and typical output. Reserve UTF-8 bytes plus 4,096 input tokens at the highest applicable rate and full output allowance. Replace reservations with settled receipt costs. Keep unknown bills reserved and reconcile ambiguous submissions before retrying. Recovery preserves existing ledger entries and receipts.

The optional `run_regrade.py --work local/revision-pilot-b1 --dry-run` inspects the follow-up. Fix version A, select evidence independently twice, then judge each set of claims, sentence IDs and roles twice with identical instructions. Regraders see no prior scores or reasons. They return usability, exclusion reason, four dimension reservations, rationale, half-step rationale, grade and rewrite advice. Restore the original evidence and apply the V1 validator. A missing extraction skips both dependent judgments. Exact second-step requests and costs become available after extraction.

## Redactions

The product can produce blocks containing `[URL]` or `[redacted]`. Its `Evidence.locate()` rejects quotations containing either placeholder. All four slots for an identical smoke control failed because block `I0004` contained `[URL]`. Subsequent preparation scans numbered blocks with the product's `REDACTION` rule, reports each matching block privately and stops sealing that batch. The smoke archive retains the observed failures.

## Analysis and offline tests

```sh
.venv/bin/python -m evaluation.revision_pilot.analyze_pilot --work "$batch_dir"
.venv/bin/python -m evaluation.revision_pilot.analyze_pilot --work local/revision-pilot \
  --preview --output-dir "$batch_dir/smoke-replay"
.venv/bin/python -m pytest -q tests evaluation/revision_pilot \
  -o cache_dir="$batch_dir/test-cache" --basetemp="$batch_dir/test-tmp"
```

A completed run with both ballots produces `report.md` and `summary.json`. Use `--preview` during preparation to distinguish pending requests and ballots, indistinguishable pairs and technical missingness. Use the paper as the unit. Report mutually exclusive outcomes and denominators by sample type, reference direction and change magnitude. Model ties are indistinguishable, with correct human-reference ties counted separately. A directional call on a human no-change pair is a false positive. Keep wrong-direction calls and reader disagreement separate, with undefined accuracy left missing.

Route A reports absolute total differences of 0, 0.5, 1.0 and ≥1.5 by material type, plus technical missingness. The L1 distribution and equal totals with positive L1 reveal offsetting dimension changes. Route B reports false positives among all polish controls and, separately, human no-change real revisions. Keep technical failures in those denominators. Report polish preference and identical controls separately. Private pair tables place both readers' change/gap evidence alongside Route A's dimensions, reasons, half-step rationale, reservations and quotes and Route B's two presentation orders. Recover missing legacy explanations only from a matching slot receipt after verifying the score, claim and quotes. Use `--output-dir` to write a separate report. This small sample cannot establish the reliability of a half-point revision difference.
