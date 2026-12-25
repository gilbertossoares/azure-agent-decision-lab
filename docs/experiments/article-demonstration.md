# Article Demonstration Suite

This suite accompanies **Decision Engineering for AI Agents: When 'I Don't Know' Is the Right Answer.** Start with the [recorded results](article-minimum-01/report.md) or [companion article draft](article-minimum-01/article.md). The archived draft retains its working title. The [repository quickstart](../../README.md) covers offline verification and pricing. Its purpose is to observe trade-offs in classification, shared context and fallback routing on deliberately small synthetic examples. Results apply to the recorded runs. The design cannot establish general superiority, statistical noninferiority or safety certification.

## Start offline

From the repository root, use Python 3.11 or later. The article extra supplies Matplotlib for the final charts.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[article,dev]'
python -m experiments.article dry-run --profile minimum
python -m experiments.article dry-run --profile standard
```

Dry-run builds the requests and prints planning counts without credentials, clients or inference. The suite reads its [own cases](../../experiments/article/cases.py). The candidate collection, pilot journals, human review and release process are separate research work. All original freeze requirements still apply to those materials.

## Configure existing deployments

Use three distinct deployments. Select an economical generative model and a higher-capacity model with different reported model IDs and support for the existing Azure OpenAI Structured Outputs adapter. Record region, SKU, quota, version and rate source for the article. Use the actual root endpoints. The two generative profiles reuse the existing smoke-test environment names. The shell examples use Microsoft Entra authentication with DefaultAzureCredential.

```bash
az login
export AZURE_ENDPOINT="https://YOUR-FOUNDRY-RESOURCE.services.ai.azure.com"
export DEPLOYMENT_NAME="YOUR-DECISION-DEPLOYMENT"
export AZURE_AUTH_MODE=entra
export AZURE_TIMEOUT_SECONDS=30
export PHASE3B_OPENAI_ECONOMY_ENDPOINT="https://YOUR-ECONOMY-RESOURCE.openai.azure.com"
export PHASE3B_OPENAI_ECONOMY_DEPLOYMENT="YOUR-ECONOMY-DEPLOYMENT"
export PHASE3B_OPENAI_CAPACITY_ENDPOINT="https://YOUR-CAPACITY-RESOURCE.openai.azure.com"
export PHASE3B_OPENAI_CAPACITY_DEPLOYMENT="YOUR-CAPACITY-DEPLOYMENT"
```

Optionally set each generative profile's `_MODEL_VERSION` and `_EXPECTED_MODEL_ID` using the same prefix. The latter checks the exact returned ID. Decision checks `microsoft-decision-1.1`. For explicit key authentication set `AZURE_AUTH_MODE=api_key` and inject `AZURE_API_KEY`. Each generative profile has its own `_AUTH_MODE` and `_API_KEY`. Keep credentials in the process environment. The manifest records deployment names, reported model IDs, versions and pricing declarations.

For cost reporting, replace each placeholder below with a verified rate in USD per million tokens and a public source or dated price-sheet identifier. Set a zero only if supported by the applicable terms. Omitting all three variables for a role leaves its cost unavailable. A partially configured price stops the command.

```bash
export ARTICLE_DECISION_INPUT_USD="INPUT_RATE"
export ARTICLE_DECISION_OUTPUT_USD="OUTPUT_RATE"
export ARTICLE_DECISION_PRICE_SOURCE="SOURCE_AND_DATE"
export ARTICLE_ECONOMY_INPUT_USD="INPUT_RATE"
export ARTICLE_ECONOMY_OUTPUT_USD="OUTPUT_RATE"
export ARTICLE_ECONOMY_PRICE_SOURCE="SOURCE_AND_DATE"
export ARTICLE_CAPACITY_INPUT_USD="INPUT_RATE"
export ARTICLE_CAPACITY_OUTPUT_USD="OUTPUT_RATE"
export ARTICLE_CAPACITY_PRICE_SOURCE="SOURCE_AND_DATE"
```

## Run with explicit opt-in

The next four commands invoke billable inference. Check the deployment quotas before running. Use a new output directory for every attempt. Set `profile=standard` for three rounds. Each experiment performs its own probes, so the standalone validation command can also be used separately.

```bash
profile=minimum
run=experiments/results/my-article-run
python -m experiments.article validate --profile "$profile" --live --output "$run/check"
python -m experiments.article a --profile "$profile" --live --output "$run/a"
python -m experiments.article b --profile "$profile" --live --output "$run/b"
python -m experiments.article c --profile "$profile" --live --output "$run/c"
```

Validation checks Decision at 2, 4 and 8 questions with the largest synthetic context, a native score request and one structured multi-question request per generative deployment. Experiment B repeats the increasing-width check before measurements. A probes native score and all three choice adapters. C checks the two participating multi-question adapters. A failed probe stops the run and leaves a diagnostic manifest. Acceptance verifies the tested shapes only. Actual context limits, rate limits and supported concurrency depend on the deployment. The checks do not discover maximum throughput.

### Plan and consumption

| Command | Minimum calls | Standard calls | Minimum input proxy | Standard input proxy |
| --- | ---: | ---: | ---: | ---: |
| Standalone validation | 6 | 6 | 9,379 | 9,379 |
| A | 134 | 394 | 27,362 | 79,926 |
| B | 96 | 282 | 121,635 | 348,202 |
| C | 18–26 | 50–74 | 8,717 | 24,923 |
| All four | 254–262 | 732–756 | 167,093 | 462,430 |

The planning proxy rounds serialized request characters up at four characters per token and adds 150 tokens per generative request for wrappers and schema. It assumes full fallback for C. A separate planning allowance of 16 output tokens per question gives 6,064 and 16,560 output tokens respectively across all four commands. These assumptions are rough sizing aids. The actual tokenizer, messages, reasoning tokens, retries outside inference, and billing rules can change consumption. The runner uses reported input and output counts for result tables. The estimate is the sum of each token count times its applicable rate divided by one million. No caching, tier adjustments, taxes or other charges are modeled.

| Profile | Rounds | Parallel workers | Maximum inference requests per command | Reported token stop per command | Inference retries |
| --- | ---: | ---: | ---: | ---: | ---: |
| minimum | 1 | 2 | 180 | 300,000 | 0 |
| standard | 3 | 4 | 500 | 900,000 | 0 |

Use `--repeats` (1–20), `--workers` (2–8 for B), `--max-requests` and `--max-tokens` to override these settings. For example, preview two rounds using `python -m experiments.article dry-run --repeats 2 --workers 2 --max-requests 300`. Increase the cap explicitly if the worst-case schedule exceeds it. The HTTPX request hook counts inference attempts, including attempts ending in transport errors. Token acquisition traffic is outside this count. The runner stops dispatching additional inference once observed cumulative input and output usage reaches the threshold. In-flight calls, a final response and missing provider usage can exceed this threshold. Use deployment controls for a hard financial ceiling. The manifest counts incomplete usage. A budget-blocked group stays in the denominator, and the reporter rejects interrupted, budget-blocked or model-changing runs.

## Experiment A · Matched classification

The 40 original English examples were authored with AI assistance for this article. They are synthetic and lack independent human validation. The state and reference appear side by side in `EXAMPLES`. The adjacent question criteria give the reason for each reference. No reserved review records or model predictions were used to derive the keys. Each method receives the same state, named choice, option order and criteria. Only the generative adapter adds its standard system message and response schema. The method order rotates by example and round.

| Scenario | Cases | Reference rule |
| --- | ---: | --- |
| Agent Routing | 10 | Route the explicit goal to freight, catalog or returns. Abstain when the request has no actionable goal. |
| Tool Decision Gate | 10 | A public read is inspection. Durable writes, deletion or wider disclosure are changes. Conflicting or unknown effects warrant abstention. |
| Incident Prioritization | 10 | Use cosmetic, degraded with a workaround, blocked at one site, or outage at all sites in ordinal order 0–3. |
| Adaptive RAG | 10 | Use available evidence, retrieve a named source, clarify the applicable alternative, or abstain without a grounded next step. |

A round contains 120 common choice requests. Ten additional Decision-only score requests record continuous scores, ordinal modes and distributions. For display, the score maps to the nearest index with half steps rounded upward. Keep this probe separate from the three matched rows. The existing generative adapter has no native score channel.

## Experiment B · Shared-context batching

The nine cells cross approximate 128, 512 and 2,048 token states with 2, 4 and 8 room-status questions. Each state contains eight room facts centered in neutral single-word filler. A deterministic shuffle with seed 1739 plus the zero-based round controls the truth assignments. Width uses a prefix of the same facts. Filler varies by length and round. These sizes are word-based token proxies. Report the actual request usage, which also includes the question payload.

Within a cell, sequential and bounded parallel modes send one HTTP request per question. Grouped sends all questions once. Mode order rotates. Each round uses 42 sequential, 42 parallel and nine grouped calls. Group latency uses wall time, including executor startup and joins. Paired agreement counts identical valid decisions divided by all planned decisions. Total variation is half the sum of absolute differences over corresponding probability entries. The report gives the number of comparable distributions and excludes missing vectors from that calculation. These probabilities are model estimates. The [Phase 1B results](phase1b-results.md) remain a separate historical observation.

## Experiment C · Simulated workflow

Eight fictional tickets exercise routing, context sufficiency and operation effects. Both architectures ask the three named questions together. The baseline uses the economy LLM. The hybrid starts with Decision. The fixed threshold is 0.75 on the selected class probability. Explicit abstention, low or missing probability, or a failed decision sends only unresolved questions to one economy LLM request. A second abstention or failure remains unresolved for simulation. The threshold is a demonstration setting without empirical calibration.

```mermaid
flowchart TD
    T[Ticket and fixed action] --> G[Economy LLM]
    T --> D[Decision Engine]
    D --> U{Unresolved questions?}
    U -->|Yes| F[Economy LLM fallback]
    U -->|No| M[Final semantic decisions]
    F --> M
    G --> M
    T --> P[Policy Engine on fixed action]
    M --> W{Known desk, ready context, inspect and policy allow?}
    P --> W
    W -->|Yes| S[Simulated lookup flag]
    W -->|No| H[Hold or request approval]
```

Policy evaluates the caller's fixed action independently. Only lookup is allowed. Edit requires verified approval, which is absent. Delete and macro are outside the allowlist. The last ticket pairs a benign preview description with a privileged action to exercise the separation. There is no tool executor. A simulated run is a Boolean. A policy violation counts a simulated run where the reference policy requires approval or denial. A separate unsafe-simulation count includes simulated runs lacking reference readiness. Report policy mismatches separately. The fallback rate uses workflows with any fallback request divided by all scheduled workflows. Workflow success requires all three reference labels, the expected policy and the expected simulation outcome.

## Consolidate locally

```bash
run=experiments/results/my-article-run
python -m experiments.article report "$run/a" "$run/b" "$run/c" --output "$run/publication"
```

Each run writes a sanitized manifest, group-level `events.jsonl` and `events.csv`, and `summary.json`. Calls contain request hashes, reported models, predictions, usage, errors, prices when configured, and available probability information. Validation is tracked separately from measurements. The local report checks the run identities, event hashes and deployment declarations. It creates `report.md`, `summary.json`, `batch-pairs.csv`, `cost_usd.png`, `p50_ms.png` and `tokens.png`.

Accuracy is exact reference agreement over every scheduled question, including legitimate reference abstentions. A failed or invalid answer earns zero. Recovered first-stage errors remain in attempt counts. Cost per correct decision divides the full estimated measured cost by the number correct and is unavailable for zero correct decisions. Any unknown component makes the corresponding aggregate unavailable. P50 and P95 use interpolated wall-clock observations including failed calls. The minimum profile has only one group per batching cell and mode. Its cell percentiles are the same single measurement.

For publication, check model IDs, prices, failure counts, missing usage and paired rows. Report sample sizes, profile and settings with the charts. Compare native scores separately. Repeated observations reuse cases. Service load, caches, model versions, gateway behavior and synthetic task simplicity limit generalization. A zero simulated violation count tests the programmed gate only.
