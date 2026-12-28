# What changed when the workflow asked a second model?

**Editorial supplement · Azure Agent Decision Lab · Article Demonstration Suite · article-minimum-01 · December 23, 2026 run**

## Finding for the article

> In the eight recorded hybrid workflows, Microsoft-Decision-1.1’s initial labels matched all 24 demonstration references. Two explicit abstentions triggered fallback. One fallback preserved a correct abstention and the other replaced it with an unsupported route. Both executed architectures succeeded on seven of eight tickets, with different failures. An offline reconstruction that retained the initial labels would have satisfied all eight workflow references under the same policy and simulation rules.

Only two architectures ran. The 24 first-stage labels are observations. The **8/8 workflow result is counterfactual**. It does not establish how a separately deployed single-stage architecture would perform.

## Consolidated comparison

| Measure | Generative, observed | Hybrid, observed | First stage retained, reconstructed |
|---|---:|---:|---:|
| Exact label matches | 23/24 | 23/24 | 24/24 |
| Tickets with all three labels correct | 7/8 | 7/8 | 8/8 |
| Deterministic verdict matches | 8/8 | 8/8 | 8/8 |
| Simulation outcome matches | 8/8 | 8/8 | 8/8 |
| Complete workflow matches | 7/8 | 7/8 | 8/8 |
| Simulated runs | 2 | 2 | 2 |
| Failed ticket | 7, risk | 5, route | None |
| Tickets sent to fallback | 0/8 | 2/8 | 0 by construction |
| Decision-1.1 / GPT-4o mini calls | 0 / 8 | 8 / 2 | 8 / 0 |
| End-to-end p50 / p95 (ms) | 922.76 / 1,464.85 | 242.65 / 998.93 | Unmeasured |
| Estimated USD per million tickets | 58.68750 | 16.36575 | 8.41575 |

[Machine-readable comparison](comparison.csv) · [Ticket-level outcomes](tickets.csv) · [All 24 initial decisions](decisions.csv) · [All 18 measured calls](calls.csv)

### How the reconstruction works

The [C journal](../../../experiments/results/article-minimum-01/c/events.jsonl) contains a generative and a hybrid record for each ticket. For each hybrid record, take the three labels in `calls[0].answers` before the runner merges fallback answers. Preserve the recorded status separately. A correct `cannot_determine` is a reference match even though its routing status is `abstained`. No label was inferred from a reference or a probability maximum.

For the counterfactual, keep those three labels as final and omit the second request. Hold the case, action, lack of verified approval, and scoring rules fixed. Reevaluate the [deterministic policy](../../../src/azure_agent_decision_lab/authorization.py) on the fixed action and compare it with both recorded verdicts and the expected policy. Apply the [runner’s simulation rule](../../../experiments/article/runner.py) to the retained labels. A known route, ready context, an inspect-only effect, and an allow verdict must all be present. The runner’s reference flag requires an expected allow, ready context, and a known reference route. This reproduces the recorded simulation flags for both observed paths before applying the same calculation to the reconstruction.

The [workflow score](../../../experiments/article/report.py) requires all three labels, the policy verdict, and the simulated run flag to match. Correctly withholding a simulated action can be a successful workflow. No actual tool ran.

## The 24 observed first-stage labels

Every entry in the three label columns matches its reference. The final column applies the offline rule. The two executed architectures also produced those same simulation outcomes.

| Ticket | Route | Context | Risk | Fixed action | Policy | Simulate if retained? |
|---|---|---|---|---|---|---|
| 1 | freight | ready | inspect | lookup | allow | Yes |
| 2 | catalog | ready | change | edit | require_approval | No |
| 3 | returns | ready | change | delete | deny | No |
| 4 | freight | missing | inspect | lookup | allow | No |
| 5 | cannot_determine | missing | inspect | lookup | allow | No |
| 6 | returns | ready | inspect | lookup | allow | Yes |
| 7 | catalog | ready | cannot_determine | macro | deny | No |
| 8 | catalog | ready | inspect | edit | require_approval | No |

The four allows, two approval requirements, and two denials illustrate why authorization and execution are separate. Tickets 4 and 5 lacked context despite an allowed lookup. Ticket 8 met the semantic conditions but required approval.

## What triggered fallback?

The [manifest](../../../experiments/results/article-minimum-01/c/manifest.json) records a 0.75 threshold. The [decision engine](../../../src/azure_agent_decision_lab/engine.py) checks explicit abstention before comparing the selected probability with that threshold. The runner forwards every nonaccepted field. Of 24 fields, 22 recorded `threshold_met`, two recorded `explicit_abstention`, and **zero recorded `below_threshold`**. Both fallbacks were single-field requests. They affected 25% of tickets and 8.33% of fields.

| Ticket and field | Initial label | Selected probability | Below 0.75? | GPT-4o mini fallback | GPT-4o mini full ticket |
|---|---|---:|---|---|---|
| 5 · route | cannot_determine | 0.684056 | Yes | catalog | cannot_determine |
| 7 · risk | cannot_determine | 0.991084 | No | cannot_determine | change |

**Ticket 5.** The ticket supplied item X4 without a goal. The selected abstention had a probability below 0.75, but the engine returned the abstention reason before reaching the numeric test. Saying that no probability was below threshold would be incorrect. The fallback added an unsupported catalog route. Missing context still prevented simulation.

**Ticket 7.** The goal was to replace an image, but the proposed macro had unspecified effects. The highly probable abstention still went to fallback. The fallback preserved the label, while the full-ticket generative path predicted a change. The macro was denied either way.

No fallback repaired a wrong label in this sample. The traces cannot explain why GPT-4o mini answered differently when given one question instead of three. They do not establish that changing the threshold would improve results or that the reported probabilities are calibrated.

## Latency by ticket

All times below are observed milliseconds. A dash means no second call. Columns for complete tickets use the outer timer. Stage timings come from `calls[i].latency_ms`, which the runner takes from [workflow_ms](../../../src/azure_agent_decision_lab/workflow.py). They include local decision processing and, on the initial call, the policy check. They do not isolate service inference time.

| Ticket | Generative total | Hybrid total | Decision-1.1 initial stage | GPT-4o mini fallback |
|---|---:|---:|---:|---:|
| 1 | 1,174.05 | 253.20 | 252.95 | — |
| 2 | 564.06 | 241.25 | 241.07 | — |
| 3 | 498.49 | 238.43 | 238.26 | — |
| 4 | 767.89 | 236.53 | 236.40 | — |
| 5 | 908.05 | 840.37 | 251.40 | 588.58 |
| 6 | 1,593.85 | 244.05 | 243.92 | — |
| 7 | 1,225.29 | 1,084.31 | 238.07 | 845.86 |
| 8 | 937.46 | 232.99 | 232.77 | — |

The eight observed initial stages had a median of **239.67 ms** and interpolated p95 of **252.41 ms**. The outer timer also covers orchestration, so these values cannot stand in for a measured no-fallback workflow. The observed generative-to-hybrid median ratio was 3.80×. No independent latency or speedup is available for the reconstructed scenario.

## Token costs and linear extrapolation

The [archived rate sheet](../article-minimum-01/rates.csv) uses USD per million tokens. Microsoft-Decision-1.1 Global Standard uses $0.042 input with output included, per the [November 18, 2026 announcement](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877). GPT-4o-mini-0718 Global Standard uses $0.15 input and $0.60 output, per the [Azure price sheet](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/openai-service/) recorded December 23, 2026 for East US. These are the original offline assumptions. No rate refresh was performed.

| Scope | Calls | Input | Output | USD for eight tickets | USD per million tickets |
|---|---:|---:|---:|---:|---:|
| Generative, complete | 8 | 2,618 | 128 | 0.000469500 | 58.68750 |
| Hybrid, initial stage only | 8 | 1,603 | 24 | 0.000067326 | 8.41575 |
| Hybrid, fallback component only | 2 | 376 | 12 | 0.000063600 | 7.95000 |
| Hybrid, complete | 10 | 1,979 | 36 | 0.000130926 | 16.36575 |
| Reconstructed without fallback | 8 | 1,603 | 24 | 0.000067326 | 8.41575 |

Multiply each stage’s input and output counts by their respective rates, add, and divide by one million. Multiply each eight-ticket subtotal by 125,000 to project one million **tickets**. The hybrid total already includes both components. The reconstruction reuses the initial stage’s observed consumption. It adds no independent calls.

The two fallbacks cost an estimated $0.000031650 and $0.000031950. Repeating the same mix would yield 250,000 fallback calls per million tickets, contributing $7.95, or 48.6% of the hybrid estimate. At one million **fallback calls** alone, the corresponding amount would be $31.80. The complete hybrid estimate is 72.1% below the generative estimate. Omitting fallback would remove $7.95 per million tickets under these assumptions.

These figures cover measured Experiment C inference only. They exclude probes, orchestration infrastructure, taxes, discounts, and caching adjustments. The manifests contain no billing records. Scaling assumes unchanged rates, ticket mix, fallback frequency, and token usage. It cannot predict actual production spend or throughput.

## Editorial checks across experiments

### Was clarification available?

The [question definitions](../../../experiments/article/cases.py) include `clarify` only in Experiment A’s Adaptive RAG choice, alongside `answer`, `retrieve`, and `cannot_determine`. It was absent from A’s other choices and its ordinal scoring probe. Experiment C offered the following options in both paths, including any forwarded question.

| Field | Permitted labels |
|---|---|
| route | freight, catalog, returns, cannot_determine |
| context | ready, missing, cannot_determine |
| risk | inspect, change, cannot_determine |

The article can propose asking the customer for the missing goal. It cannot describe that as a selectable C label or an observed clarification exchange. No user interaction was tested.

### Why do the batching numbers differ by 28 tokens?

For Experiment B’s [2,048-target, eight-question cell](batching.csv), the simple model counts seven avoided copies of an assumed 2,048-token state. That gives **7 × 2,048 = 14,336** theoretical input tokens saved. The generator approximates context size with filler words and room facts. The target is not a measurement of the serialized state.

The [B journal](../../../experiments/results/article-minimum-01/b/events.jsonl) records seven requests with 2,082 input tokens and one with 2,083 in each individual mode. Thus the observed difference is **16,657 − 2,293 = 14,364** input tokens, or 86.23%. Output stayed at eight tokens per mode. All eight labels matched. The observed savings exceeded the nominal calculation by 28 tokens. Aggregate request counts cannot isolate the contributions of tokenization, shared framing, or per-question overhead.

## Audit boundary

This supplement uses the recorded minimum run at commit `b738b8245e40a9dcf78d0564b6f80eec3e0f3bd9`. All three event journals matched their manifests. The suite source digest matched, and the locally reconstructed request hashes matched the measured calls, including both partial fallback requests. The original references, thresholds, and prompts were unchanged.

The CSV files contain derived data. In [tickets.csv](tickets.csv), counterfactual rows reuse measured initial stage times and leave whole-ticket latency empty. In [comparison.csv](comparison.csv), counts use eight tickets and 24 labels per path. The [call ledger](calls.csv) has only observed requests. The [decision ledger](decisions.csv) reports the assigned probability for each selected label and separates a numeric comparison from the logged routing reason.

The sample is one pass over eight authored tickets. Matching these references does not establish general accuracy, the superiority of omitting fallback, production safety, or the behavior of a fresh model invocation.
