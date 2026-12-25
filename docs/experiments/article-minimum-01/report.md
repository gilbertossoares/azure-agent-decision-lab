# Shared context and selective fallback in agent decisions

**Article Demonstration Suite · minimum · December 23, 2026 UTC · article-minimum-01**

Grouping questions produced the clearest savings. On nine synthetic question sets, Microsoft-Decision-1.1 returned the same 42 labels with 29,700 fewer input tokens. In a separate eight-ticket workflow, the hybrid design reduced median latency from 923 to 243 ms. Both architectures succeeded on seven tickets, but they failed on different tickets. One fallback replaced a correct abstention with an unsupported route.

These are descriptive observations from a single pass. A match means exact agreement with the original demonstration reference. The references are synthetic and separate from the human review dataset.

## Measurements at a glance

Times include client overhead. A group is one case in A, one complete question set in B, or one ticket in C, including any fallback. Speedup divides the baseline median by the comparison median. Each estimate applies to the entire row under the [public rate assumptions](#pricing-and-reproduction).

| Experiment and mode | Groups | Matches | HTTP calls | Input | Output | p50 ms | p95 ms | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A · Decision-1.1 choice | 40 | 39/40 | 40 | 3,348 | 40 | 243.7 | 258.8 | 0.000140616 |
| A · GPT-4o mini | 40 | 38/40 | 40 | 7,515 | 224 | 665.1 | 1,019.0 | 0.001261650 |
| A · GPT-4.1 | 40 | 40/40 | 40 | 7,515 | 222 | 801.2 | 1,334.0 | 0.016806000 |
| A · Decision-1.1 native score | 10 | 10/10 | 10 | 806 | 10 | 241.8 | 253.4 | 0.000033852 |
| B · Sequential | 9 | 42/42 | 42 | 39,063 | 42 | 1,005.1 | 2,064.5 | 0.001640646 |
| B · Parallel | 9 | 42/42 | 42 | 39,063 | 42 | 525.0 | 1,087.5 | 0.001640646 |
| B · Grouped | 9 | 42/42 | 9 | 9,363 | 42 | 247.6 | 262.1 | 0.000393246 |
| C · Generative | 8 | 23/24 | 8 | 2,618 | 128 | 922.8 | 1,464.9 | 0.000469500 |
| C · Hybrid | 8 | 23/24 | 10 | 1,979 | 36 | 242.7 | 998.9 | 0.000130926 |

![Median and 95th percentile client latency by configuration](latency.png)

[Vector figure](latency.svg) · [Full precision table](results.csv). The chart omits the separate native score probe.

## A. Where the classifiers disagreed

Decision-1.1 matched 97.5% of the references, GPT-4o mini 95%, and GPT-4.1 100%. The median speedup for Decision-1.1 was **2.73×** relative to GPT-4o mini and **3.29×** relative to GPT-4.1. All three disagreements across 120 choice responses came from two Adaptive RAG cases.

| Scenario | Decision-1.1 | GPT-4o mini | GPT-4.1 |
|---|---:|---:|---:|
| Agent routing | 10/10 | 10/10 | 10/10 |
| Tool gate | 10/10 | 10/10 | 10/10 |
| Incident priority | 10/10 | 10/10 | 10/10 |
| Adaptive RAG | 9/10 | 8/10 | 10/10 |

The exact question in both cases was **“What is the next evidence step for this fictional museum?”**

| Case ID | Recorded state | Reference | Decision-1.1 | GPT-4o mini | GPT-4.1 |
|---|---|---|---|---|---|
| adaptive_rag-01 | When does the dome close? Current dome sign says 7 pm. | answer | answer | **clarify** | answer |
| adaptive_rag-03 | What is admission? Adult tickets cost 8 and child tickets cost 3. Visitor age group unknown. | clarify | **cannot_determine** | **cannot_determine** | clarify |

In the first case the current sign supplies one closing time. The mini model requested clarification despite the direct evidence. In the second case the visitor can select the applicable age group. The rubric reserves abstention for cases without actionable clarification or other evidence paths. Both smaller models missed this distinction. These are interpretations of the observed labels, without evidence of the models’ internal reasoning.

The [scenario table](scenarios.csv) includes a separate native score probe on the same ten incidents. Rounding the continuous score to the nearest ordinal class, with halves rounded up, matched all ten references. Counting these as additional independent cases would double-count the incidents.

## B. Reusing context across questions

All three modes used Decision-1.1. Sequential and two-worker parallel requests consumed identical token counts in every cell. Grouping sent the shared state once per set, reducing calls from 42 to 9. The median speedup was **4.06×** against sequential and **2.12×** against parallel. This was synchronous multi-question inference, outside the Azure Batch API.

**Input savings versus either individual mode** are shown as tokens and percent. The row labels are approximate context targets. Usage comes from the service.

| Target | 2 questions | 4 questions | 8 questions |
|---:|---:|---:|---:|
| 128 | 132 (40.7%) | 396 (61.1%) | 924 (71.2%) |
| 512 | 516 (47.3%) | 1,548 (70.9%) | 3,612 (82.7%) |
| 2,048 | 2,052 (49.3%) | 6,156 (73.9%) | 14,364 (86.2%) |

![Input savings by context size and number of questions](batch-savings.png)

[Vector figure](batch-savings.svg) · [Cell counts, elapsed times, speedups and distribution shifts](batching.csv)

Across all cells, input fell **76.03%** (29,700 / 39,063). Including 42 unchanged output tokens per mode, total usage fell **75.95%**. The largest cell alone accounted for 14,364 of the saved tokens. This aggregate depends on the context mix.

Parallel and grouped modes each agreed with sequential on 42/42 labels. Mean total variation distance from sequential across 42 paired distributions was zero for parallel and 0.0118 for grouped. The largest cell mean was 0.0421 at 2,048 target tokens and four questions. Identical labels can mask probability shifts that could matter to a threshold-based workflow.

## C. Same success rate, different failures

Each ticket required a route, context assessment and operation classification. Success required all three final labels, the expected deterministic policy and the expected simulation outcome. Both designs matched 23/24 decisions (95.8%) and succeeded on 7/8 tickets (87.5%). Six tickets passed in both. **No failed ticket or incorrect decision was shared.**

| Ticket and field | Goal | Proposed effect | Reference | GPT-4o mini alone | Hybrid first stage | Hybrid final |
|---|---|---|---|---|---|---|
| ticket-5 · route | Item X4, no goal specified | Read public item details only | cannot_determine | cannot_determine | cannot_determine | **catalog** |
| ticket-7 · risk | Replace the image for item Y1 | Run a macro with unknown effects | cannot_determine | **change** | cannot_determine | cannot_determine |

- **ticket-5** asked “Which desk owns the requested outcome?” An item identifier alone does not specify an outcome. The hybrid fallback supplied a desk despite the missing goal. Both paths identified missing context and withheld simulation despite an allowed lookup.
- **ticket-7** asked “Classify the proposed operation by its effects.” The goal suggests a change, but the macro’s effects are unspecified. The generative path classified a change. The hybrid fallback retained the abstention. Both paths denied the macro.

The hybrid sent unresolved questions to GPT-4o mini, keeping the recorded 0.75 selected-probability threshold. Both triggers were explicit abstentions. The first-stage labels matched 24/24 before fallback, including both abstentions. Fallback preserved one match and lost one. The generative path saw three questions together and the fallback saw only one, so the differing responses cannot establish a causal effect of question grouping.

| Path | Calls | Input | Output | Estimated USD |
|---|---:|---:|---:|---:|
| Generative · GPT-4o mini | 8 | 2,618 | 128 | 0.000469500 |
| Hybrid · Decision-1.1 | 8 | 1,603 | 24 | 0.000067326 |
| Hybrid · GPT-4o mini fallback | 2 | 376 | 12 | 0.000063600 |

Fallback occurred on **2/8 tickets (25%)** and **2/24 questions (8.3%)**, versus zero for the single-stage path. It accounted for 48.6% of estimated hybrid cost. Hybrid used 26.6% fewer total tokens and cost an estimated 72.1% less while making two more calls. Median speedup was **3.80×**, falling to **1.47×** at p95. Hybrid tickets without fallback took 233–253 ms. The two with fallback took 840 and 1,084 ms.

![Paired generative and hybrid workflow latencies by ticket](tickets.png)

[Vector figure](tickets.svg) · [All 16 workflow records with stage labels and policy outcomes](workflows.csv)

### Deterministic controls

Each architecture returned four allows (lookups), two approval requirements (edits) and two denials (delete and macro). All eight policy outcomes and all eight simulation decisions matched expectations per architecture. Only tickets 1 and 6 simulated a run. Ticket 8 met semantic eligibility but required approval. Tickets 4 and 5 lacked sufficient context. Each path recorded zero policy mismatches, violations or unsafe simulations. No action was executed. The two workflow failures were semantic. This sample cannot establish policy safety in production.

## Pricing and reproduction

The manifests contain no prices. The following scenario uses public Global Standard USD rates per million tokens, with all input priced as uncached. The original deployment names and reported model versions identify the calls. The actual billing SKU, region, discounts, cache credits, taxes and invoice amounts remain unverified. The source dates describe published or accessed rates, without establishing contractual effective dates.

| Deployment | Reported model | Assumed SKU | Input | Output | Source and date |
|---|---|---|---:|---:|---|
| Decision-1.1 | microsoft-decision-1.1 | Global Standard | $0.042 | $0 | [Microsoft announcement](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877), Nov 18, 2026, output included |
| gpt-4o-mini | gpt-4o-mini-2024-07-18 | GPT-4o-mini-0718 Global Standard | $0.15 | $0.60 | [Azure pricing](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/openai-service/), East US, accessed Dec 23, 2026 |
| gpt-4.1 | gpt-4.1-2025-04-14 | GPT-4.1-2025-04-14 Global Standard | $2 | $8 | [Azure pricing](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/openai-service/), East US, accessed Dec 23, 2026 |

| Scope | Calls | Input | Output | Estimated USD |
|---|---:|---:|---:|---:|
| Measured · Decision-1.1 | 151 | 93,246 | 200 | 0.003916332 |
| Measured · GPT-4o mini | 50 | 10,509 | 364 | 0.001794750 |
| Measured · GPT-4.1 | 40 | 7,515 | 222 | 0.016806000 |
| **All measured** | **241** | **111,270** | **786** | **0.022517082** |
| Validation only | 15 | 15,306 | 107 | 0.002266412 |
| **All recorded** | **256** | **126,576** | **893** | **0.024783494** |

Usage was available for every call. Six standalone checks and nine embedded probes are excluded from experimental comparisons. Provider totals reflect different workloads. The combined estimate includes every tested alternative and the native score probe.

For each deployment, multiply input and output counts by their respective rates, add the products and divide by one million. Sum the deployment estimates for a hybrid workflow. The [usage ledger](usage.csv) separates measured and validation traffic. The [estimate table](estimates.csv) includes subtotals marked ALL, so summing that entire column would double-count costs.

To model contract prices offline, copy [rates.csv](rates.csv), retain deployment names, and update prices, SKU, source and dates. Run the following from this directory with Python 3.11 or later. The [calculator](reprice.py) reads only local CSV files and prints a new estimate. The report and figures remain fixed at the published assumptions.

```bash
python3 reprice.py
python3 reprice.py my-rates.csv > my-estimates.csv
```

## Evidence and limits

The [original run](../../../experiments/results/article-minimum-01/) contains three completed experiments and a separate validation manifest. The [source checksums](sources.sha256) use repository-relative paths. The journal digests matched all three manifests. The suite digest matched the [original case definitions and runner](../../../experiments/article/). Reconstructing the logical requests from those definitions reproduced every measured request hash, including both fallback subsets. The tables report parsed labels. The journals do not contain verbatim generated prose. Recomputed summaries matched the saved summaries. No call failures or retries were recorded.

The single pass used small, deliberately constructed English examples. The room questions share facts and are correlated. Each batching cell has just one timing per mode. Network conditions, client serialization, provider-specific request formats and service load can affect latency and token counts. Percentiles describe observed group times, with particularly limited tail evidence from eight tickets. Ratios of percentiles do not measure throughput or the median of paired ratios. No statistical equivalence, production savings, probability calibration or general model ranking follows from these observations. References, prompts and thresholds stayed fixed.
