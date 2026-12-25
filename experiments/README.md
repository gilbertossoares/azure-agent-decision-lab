# Experiments

Phase 1B defines six exploratory experiments for Microsoft-Decision-1.1. Run these commands from the repository root after installing the project. See the [protocol](../docs/experiments/phase1b.md) and [methodology](../docs/experimental-methodology.md).

## Preview locally

```bash
python -m experiments.phase1b.runners.run --dry-run \
  --config experiments/phase1b/configs/minimum.json
```

The default mode is dry-run. It validates the profile and cases, reports the number of planned requests and reserved retry attempts, and leaves the results directory untouched. The minimum profile uses eight cases, 47 planned requests, a ceiling of 94 attempts including retries, and parallelism of two. A token-based cost estimate becomes available from recorded usage.

## Run with a Foundry deployment

Follow the [deployment setup](../README.md#configure-an-existing-deployment) and review the pricing basis in the [minimum profile](phase1b/configs/minimum.json). Live calls can incur Azure charges. Use a new run ID for an independent run.

```bash
python -m experiments.phase1b.runners.run --live --run-id phase1b-minimum-01 \
  --config experiments/phase1b/configs/minimum.json
```

Use `--experiment EXP-001` to select a single experiment. Repeat the flag to select several. The live command requires the Azure settings and explicit `--live` on every invocation. Run IDs use letters, digits, underscores, or dashes. The runner requires a POSIX system such as Linux or macOS for its file lock.

To resume the same run, use the same config, experiment selection, deployment, and run ID.

```bash
python -m experiments.phase1b.runners.run --live --resume --run-id phase1b-minimum-01 \
  --config experiments/phase1b/configs/minimum.json
```

## Aggregate recorded results

```bash
python -m experiments.phase1b.analysis.summarize experiments/results/phase1b-minimum-01
```

Each run directory contains `manifest.json`, `events.jsonl`, and, after aggregation, `summary.json`. Use `--output-dir PATH` on the runner to choose another results root. The default results directory is ignored by Git. Tests keep simulated journals in temporary directories. Exit code `1` means at least one planned request ended without a valid decision. Exit code `2` indicates a planning, configuration, or local persistence error.

## Phase 3

The [Phase 3 protocol](../docs/evaluation-protocol.md) defines future provider, strategy, and architectural comparisons. The [Phase 3 module](phase3) provides offline planning and metric functions. Review and release commands are documented in the [dataset workflow](../datasets/README.md).
