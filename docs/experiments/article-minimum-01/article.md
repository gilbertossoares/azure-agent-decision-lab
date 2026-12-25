# When an AI agent gets “I don’t know” right

*Three experiments with Microsoft-Decision-1.1, GPT-4o mini, and GPT-4.1 explore where agents can save time and tokens, and what a fallback can undo.*

A support ticket gave an agent an item number, X4, and no goal. The workflow asked which desk should handle the request. Delivery, catalog, and returns were all possible. Nothing in the ticket distinguished them.

Microsoft-Decision-1.1 selected `cannot_determine`. That matched the reference. The workflow treated the abstention as a reason to ask GPT-4o mini, which picked `catalog`. The second model received no new facts about what the customer wanted.

The system had spent an extra call to turn a correct answer into a wrong one.

That ticket came from the Azure Agent Decision Lab, where we tested whether separating classification from language generation could reduce the cost and latency of an agent workflow while preserving decision quality. The clearest efficiency gain came from sharing context across questions. The most revealing failure came from how the workflow interpreted an answer.

## What we measured

We ran the minimum profile of the Article Demonstration Suite once against three Azure deployments on December 23, 2026. The service reported `microsoft-decision-1.1`, `gpt-4o-mini-2024-07-18`, and `gpt-4.1-2025-04-14`.

The experiments changed one architectural choice at a time where possible. We compared models on the same classification tasks, changed how one model received multiple questions, then compared two complete decision workflows. Each experiment used synthetic English examples with predefined demonstration references. We counted exact label matches, including cases where the reference called for abstention.

We measured elapsed time at the client. The unit was one case in A, one complete question set in B, and one ticket including fallback in C. A speedup of 2× means the baseline median was twice the comparison median. Compare rows within each experiment because the units of work differ.

![Client latency by experiment. Median latency fell from 1,005 to 248 milliseconds with grouping and from 923 to 243 milliseconds in the hybrid workflow.](latency.png)

*Figure 1. Filled circles show the median and open circles show the 95th percentile. The separate incident scoring probe is excluded.*

## Experiment A — Which model should make a bounded decision?

We gave each model 40 cases, ten each for agent routing, tool gating, incident priority, and adaptive retrieval-augmented generation (RAG). Each case supplied a state, a question, and criteria for selecting one of the available labels. For the RAG cases, the decision was whether to answer, retrieve evidence, ask for clarification, or abstain.

| Model | Reference matches | Median | p95 | Input tokens | Output tokens |
|---|---:|---:|---:|---:|---:|
| Microsoft-Decision-1.1 | 39/40 (97.5%) | 244 ms | 259 ms | 3,348 | 40 |
| GPT-4o mini | 38/40 (95.0%) | 665 ms | 1,019 ms | 7,515 | 224 |
| GPT-4.1 | 40/40 (100%) | 801 ms | 1,334 ms | 7,515 | 222 |

Decision-1.1 delivered a **2.73× median speedup over GPT-4o mini** and **3.29× over GPT-4.1**. GPT-4.1 matched one more reference than Decision-1.1. With 40 examples, one decision moves the rate by 2.5 percentage points.

All three mismatches occurred on two museum questions. Both asked, “What is the next evidence step for this fictional museum?”

| State | Reference | Decision-1.1 | GPT-4o mini | GPT-4.1 |
|---|---|---|---|---|
| When does the dome close? Current dome sign says 7 pm. | answer | answer | **clarify** | answer |
| What is admission? Adult tickets cost 8 and child tickets cost 3. Visitor age group unknown. | clarify | **cannot_determine** | **cannot_determine** | clarify |

The closing time was already on the sign. The admission question had a different structure. The system knew both prices and could ask which age group applied. Under the supplied criteria, an actionable follow-up justified `clarify`. Choosing `cannot_determine` missed a way to move the conversation forward.

In a separate probe, we asked Decision-1.1 to score the same ten incidents on an ordinal scale. Rounding to the nearest class, with ties rounded up, matched all ten references. Those were ten additional calls on existing cases.

## Experiment B — How much does repeating context cost?

Imagine a museum assistant answering eight questions about which rooms are open. Each question needs the same room status list. Sending eight requests in parallel can shorten the wait, but each request still carries a copy of the list.

We tested three approximate context sizes and sets of two, four, or eight questions. For each of the nine combinations, Decision-1.1 received the questions sequentially, in parallel with two workers, or together in one synchronous request with a shared state. Grouping here means multiple questions per request. It does not use the asynchronous Azure Batch API.

| Request pattern | HTTP calls | Input tokens | Output tokens | Median per set | Matches |
|---|---:|---:|---:|---:|---:|
| Sequential | 42 | 39,063 | 42 | 1,005 ms | 42/42 |
| Parallel | 42 | 39,063 | 42 | 525 ms | 42/42 |
| Grouped | 9 | 9,363 | 42 | 248 ms | 42/42 |

Parallel execution almost halved median latency while leaving token usage unchanged. Grouping saved **29,700 input tokens (76.03%)**. Its median speedup was 4.06× over sequential requests and 2.12× over parallel requests.

![Input savings ranged from 40.7 percent for two questions at the smallest context to 86.2 percent for eight at the largest.](batch-savings.png)

*Figure 2. Each cell compares one grouped request with the corresponding individual requests. Context sizes are targets. Savings use service-reported input counts.*

The largest cell explains nearly half the total savings. Eight individual requests at the 2,048-token target consumed 16,657 input tokens. One grouped request consumed 2,293. A workload dominated by pairs of short questions would see a much smaller benefit under these conditions.

The labels stayed the same, but the probability distributions shifted. We measured the shift using total variation distance, half the sum of the absolute differences between corresponding class probabilities. Relative to sequential requests, the mean across 42 questions was zero for parallel execution and 0.0118 for grouping.

That distinction matters when a workflow routes a question based on the probability assigned to the winning label. A small shift near a threshold can change whether the workflow makes another call, even if the winning label stays the same. Experiment B measured the shift. It did not test how often that shift would trigger fallback.

## Experiment C — What happens when the workflow asks twice?

We gave two architectures the same eight support tickets. Each ticket required three decisions. Which desk owns the request? Does the ticket include a concrete goal and an item ID? Would the proposed operation inspect public information, make a change, or have unknown effects?

The **generative workflow** sent all three questions to GPT-4o mini. The **hybrid workflow** started with Decision-1.1 and sent only unresolved questions to GPT-4o mini. Its routing rule used a selected-class probability threshold of 0.75 and also escalated explicit abstentions. That threshold controlled routing. It carried no guarantee of correctness.

A ticket succeeded only if the three final labels, deterministic policy outcome, and simulated run decision all matched their references.

| Measure | Generative | Hybrid |
|---|---:|---:|
| Final decision matches | 23/24 | 23/24 |
| Successful tickets | 7/8 | 7/8 |
| HTTP calls | 8 | 10 |
| Input / output tokens | 2,618 / 128 | 1,979 / 36 |
| Median / p95 | 923 / 1,465 ms | 243 / 999 ms |
| Estimated cost for eight tickets | $0.000469500 | $0.000130926 |

The hybrid used 26.6% fewer total tokens and delivered a **3.80× median speedup** despite making two more calls. At p95, the ratio narrowed to 1.47×. Six hybrid tickets took 233–253 ms. The other two took 840 and 1,084 ms.

![Paired latency for eight tickets. Tickets 5 and 7 were the only hybrid cases that required a second call.](tickets.png)

*Figure 3. Each pair represents the same ticket. Asterisks mark the two hybrid fallbacks.*

### The same score concealed different errors

Both fallbacks followed explicit abstentions. They affected 2 of 8 tickets (25%) and 2 of 24 questions (8.3%). The first-stage labels matched all 24 references, including both abstentions.

| Ticket and decision | Reference | GPT-4o mini alone | Hybrid first stage | Hybrid after fallback |
|---|---|---|---|---|
| 5 · Route for item X4 | cannot_determine | cannot_determine | cannot_determine | **catalog** |
| 7 · Effects of a macro | cannot_determine | **change** | cannot_determine | cannot_determine |

**Ticket 5** was the opening example. GPT-4o mini abstained when asked all three questions together. Asked only for the route during fallback, it selected the catalog desk. The context assessment still recorded the missing goal, so the workflow withheld the simulated lookup.

**Ticket 7** asked to replace an item image by running a macro with unknown effects. The desired outcome suggested a change, but the question concerned what the macro would do. The generative workflow selected `change`. The hybrid retained `cannot_determine` after fallback. Policy denied the macro in both paths.

The two architectures succeeded together on six tickets. Their failures never overlapped. One fallback preserved a correct answer and the other lost one. Since the fallback prompt contained fewer questions and we observed each condition once, we cannot isolate why GPT-4o mini responded differently.

### An abstention can be a complete answer

A workflow designer needs to distinguish uncertainty about how to interpret available evidence from an absence of evidence. A second model might interpret a difficult description more effectively. It cannot recover an unstated customer goal from an item number alone.

For a routing decision like ticket 5, a useful next step would be to ask the customer what they want to accomplish. For a macro with unknown effects, the system could require a verified description of the operation before proceeding. These are design proposals for future evaluation. The recorded run used the original fallback rule throughout.

### Policy had the final say

Each architecture produced four allows, two approval requirements, and two denials. Ticket 8 illustrates why the policy check mattered. The description promised a public preview without saving, and the semantic checks passed. The proposed action was still an edit. Policy required approval, which was absent.

Only tickets 1 and 6 simulated execution. Both architectures matched all eight expected policy outcomes and all eight expected simulation decisions, with zero recorded violations or unsafe simulations. No tool executed. The model classified the request, the workflow chose the next step, and deterministic policy controlled authorization.

## What the calls would cost at public rates

The journals recorded token usage for all 241 measured calls. The manifests contained no deployment prices. We applied public Global Standard rates offline, treating all input as uncached. The figures below are estimates in US dollars. We could not verify the billed SKU, contractual discounts, cache credits, or invoice amounts.

| Deployment | Calls | Input tokens | Output tokens | USD per million input / output | Estimated USD |
|---|---:|---:|---:|---:|---:|
| Decision-1.1 | 151 | 93,246 | 200 | $0.042 / $0 | $0.003916332 |
| GPT-4o mini | 50 | 10,509 | 364 | $0.15 / $0.60 | $0.001794750 |
| GPT-4.1 | 40 | 7,515 | 222 | $2 / $8 | $0.016806000 |
| **Measured total** | **241** | **111,270** | **786** | | **$0.022517082** |

The totals include different workloads and the separate scoring probe. Fifteen validation calls added an estimated $0.002266412, bringing the recorded run to $0.024783494.

The paired comparison in C is more useful for architecture decisions. Eight first-stage calls used 1,603 input and 24 output tokens. Two fallback calls used 376 input and 12 output tokens. Those two calls accounted for **48.6% of estimated hybrid cost**. Across the same eight tickets, the hybrid estimate was 72.1% lower than the generative estimate. A different fallback frequency or price schedule would change the comparison.

We used the [Microsoft-Decision-1.1 Global Standard announcement](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877) dated November 18, 2026, and [Azure OpenAI Global Standard pricing](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/openai-service/) for GPT-4o-mini-0718 and GPT-4.1-2025-04-14, accessed December 23, 2026, with East US selected.

## What this run can tell us

The suite exercised real deployments on a small, constructed workload. Its references were defined for the demonstration, separate from the lab’s human review dataset. Agreement measures how often a response matched those references. It cannot establish general model accuracy or statistical equivalence.

The room questions shared facts, each batching cell had one observation per mode, and the workflow comparison covered eight tickets. The p95 estimates are especially sensitive to individual requests. Client overhead, network conditions, provider-specific formatting, caching, and service load may all affect the measurements. No production safety or latency guarantee follows from this run.

For teams evaluating a similar architecture, the most useful first measurement may be how often they send the same context repeatedly. Then record what each fallback changes. Count how many wrong answers it repairs, how many correct answers it overturns, and how often it simply repeats the first decision.

On ticket 5, asking the customer for the missing goal would have added evidence. Asking a second model left the evidence unchanged. A workflow that recognizes that boundary can ask a better next question.

---

*Run record — Azure Agent Decision Lab, Article Demonstration Suite, minimum profile, article-minimum-01. The [consolidated report](report.md) includes the [per-ticket traces](workflows.csv), [batching measurements](batching.csv), [usage ledger](usage.csv), and [configurable rates](rates.csv) for the [offline cost calculator](reprice.py).*
