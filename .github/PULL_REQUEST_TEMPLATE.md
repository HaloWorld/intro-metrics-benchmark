## Change and scope

Describe what changed, who is affected and which behavior a reviewer should verify.

## Experiment proposal

For changes to an evaluation standard, prompt or metric, link the registered Experiment Proposal issue (`#123`). Give the frozen comparator, the single changed variable and the registered promotion gate. Include the common-paper effect, its paired 95% interval, coverage and verdict when results are available. For other changes, enter “Not applicable” and the reason.

## Offline verification

Give the exact offline reproduction command and result, followed by the test command and its passed, failed and skipped counts. Use aggregate results or synthetic examples.

## Frozen assets and private data

- [ ] I verified that this diff leaves `prebuttal/standards/v1/` and `evaluation/benchmark_v1/` byte-for-byte intact.
- [ ] I verified that this PR contains no private `local/` files, manuscripts, identities, human reviews, credentials or raw API receipts.
