# Azure Agent Decision Lab

Companion engineering project for **Decision Engineering for AI Agents: When 'I Don't Know' Is the Right Answer.**

[Read the article draft](docs/experiments/article-minimum-01/article.md) · [Inspect the results](docs/experiments/article-minimum-01/report.md) · [Reproduce the demonstration](docs/experiments/article-demonstration.md)

A support ticket identified an item but gave no customer goal. Microsoft-Decision-1.1 correctly abstained from choosing a desk. The workflow asked GPT-4o mini to try again with the same evidence. It chose the catalog desk. The workflow still withheld the simulated lookup because the goal was missing.

The **Article Demonstration Suite** lets you trace that decision and explore two related questions. How much time does a bounded classification take? How many tokens can several questions save by sharing context?

## What the minimum run showed

The suite ran once on December 23, 2026 UTC. Times below are client medians. Matches count exact agreement with predefined synthetic references, including valid abstentions.

| Experiment | Comparison | Recorded result |
| --- | --- | --- |
| **A · Classification** | 40 cases across routing, tool gating, incident priority, and adaptive retrieval | Decision-1.1 matched 39/40 at 244 ms, GPT-4o mini 38/40 at 665 ms, and GPT-4.1 40/40 at 801 ms. |
| **B · Shared context** | Nine sets of 2, 4, or 8 questions | All modes matched 42/42. Grouping cut calls from 42 to 9 and input from 39,063 to 9,363 tokens (76.03% saved). Median time per set fell from 1,005 ms sequentially and 525 ms in parallel to 248 ms grouped. |
| **C · Selective fallback** | Eight tickets with three decisions each | Both workflows matched 23/24 labels and succeeded on 7/8 tickets. The hybrid median was 243 ms versus 923 ms for GPT-4o mini alone (3.80× speedup). |

![Input savings by shared context size and number of questions, ranging from 40.7% to 86.2%](docs/experiments/article-minimum-01/batch-savings.png)

**Why keep the intermediate decisions?** The hybrid’s first stage matched all 24 references. Two explicit abstentions triggered fallback (25% of tickets). One stayed correct and one changed to an unsupported route on ticket 5. The generative workflow failed on ticket 7 instead. Both paths matched every deterministic policy outcome. No tools executed. [Inspect the per-ticket decisions](docs/experiments/article-minimum-01/workflows.csv).

The model answers a question. The workflow decides what happens next. Deterministic policy authorizes the proposed action. The hybrid’s 0.75 threshold was uncalibrated. A class probability cannot guarantee correctness or authorize an action.

**Limits.** This single pass used small synthetic English examples. Questions shared facts, each batching cell had one observation per mode, and eight tickets provide little evidence about tail latency. Grouping preserved the labels while changing some probability distributions. Service load, request formatting, model versions, and prices can change the results. These observations cannot establish statistical equivalence, a general model ranking, production savings, or safety.

## Quickstart without Azure

Use a source checkout, Python 3.11 or later, and a POSIX shell on Linux, macOS, or WSL. Run commands from the repository root. Installation requires access to dependencies. Reading the [report](docs/experiments/article-minimum-01/report.md) requires no installation.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[article]'
python -m experiments.article dry-run --profile minimum
python -m experiments.article dry-run --profile standard
```

Both dry runs print plans without credentials, inference, or usage charges. The article uses `minimum`. Its plan allows 254–262 requests including standalone validation and embedded probes. The recorded run made 241 measured calls and 15 validation calls.

### Verify and reprice the recorded run offline

```bash
evidence=docs/experiments/article-minimum-01
grep -v '  experiments/results/article-minimum-01/\.DS_Store$' "$evidence/sources.sha256" | shasum -a 256 -c -
python "$evidence/reprice.py"
```

The original checksum list includes one local Finder metadata entry. The command excludes only that entry and checks all 23 source and result files. See the [raw run](experiments/results/article-minimum-01/) and [full measurements](docs/experiments/article-minimum-01/results.csv).

At the [recorded public Global Standard rates](docs/experiments/article-minimum-01/rates.csv), estimated inference cost was **$0.02252 measured** or **$0.02478 including validation**. The hybrid estimate was 72.1% lower for these eight tickets. The original manifests had no rates. These offline estimates assume uncached input and exclude discounts and taxes. Actual billing and the deployed SKU were unverified. For your own scenario, copy the rates CSV outside the repository, edit the rates and sources, then pass its path to `reprice.py`.

### Optional live reproduction on existing deployments

**These steps incur Azure charges.** You need inference access to Microsoft-Decision-1.1 and two Azure OpenAI deployments supporting Structured Outputs. The recorded models were GPT-4o mini (2024-07-18) and GPT-4.1 (2025-04-14). No resources are provisioned.

Copy [.env.example](.env.example) to a new local `.env` if you do not already have one. Replace the placeholders with resource root endpoints and deployment names. The economy and capacity variables use the historical `PHASE3B_OPENAI_` prefix. The suite reads exported variables. For local Entra authentication with `DefaultAzureCredential`, use the Azure CLI and load only a trusted file.

```bash
az login
set -a
source .env
set +a
```

See the [suite guide](docs/experiments/article-demonstration.md) for explicit API key mode, optional pricing, limits, and probe behavior. Keep secrets out of files you commit. The following commands require explicit `--live` for every inference step. Use a fresh directory and stop if any command fails.

```bash
run=$(mktemp -d experiments/results/local-XXXXXXXX)
python -m experiments.article validate --profile minimum --live --output "$run/check" &&
python -m experiments.article a --profile minimum --live --output "$run/a" &&
python -m experiments.article b --profile minimum --live --output "$run/b" &&
python -m experiments.article c --profile minimum --live --output "$run/c" &&
python -m experiments.article report "$run/a" "$run/b" "$run/c" --output "$run/publication"
```

The final report step runs locally. New runs are ignored by Git by default. Inspect deployment names and pricing metadata before sharing any output.

## Offline development checks

```bash
python -m pip install -e '.[dev]'
python -m pytest -q -m 'not azure and not generative_azure'
python -m ruff check .
python -m ruff format --check .
python -m pip check
```

## Extended research archive

The article has its [own cases](experiments/article/cases.py). It uses no human review data. The separate **600-case bilingual candidate collection** contains proposed labels under partial review. It has no frozen, validated benchmark release. The [Dataset Review Studio](docs/review-studio.md) is an optional local tool. Private journals, exports, and detailed review reports stay outside the public file set.

- [Dataset workflow](datasets/README.md) · [Dataset card](docs/dataset-card.md) · [Evaluation protocol](docs/evaluation-protocol-phase3b.md)
- [Direct provider examples](docs/provider-examples.md) · [Earlier API experiments](docs/experiments/phase1b-results.md) · [Decision engine](docs/phase2.md)
- [Architecture](docs/architecture.md) · [Technical decisions](docs/technical-decisions.md) · [Historical roadmap](docs/roadmap.md)

## Release information

[MIT license](LICENSE) · [Proposed v0.1.0 notes](docs/releases/v0.1.0.md) · [Security and publication review](docs/releases/readiness.md)
