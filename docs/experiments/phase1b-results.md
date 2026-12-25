# Phase 1B results

## Run and verification

Run `phase1b-minimum-01` started on December 12, 2026 at 01:19:48 UTC (December 11 in São Paulo). The provider was Microsoft Foundry and the service reported `microsoft-decision-1.1`. The manifest used eight synthetic cases, seed 1729, three repeats, two permutations, three rotated batch rounds, maximum concurrency of two, a 0.70 abstention threshold, and a maximum of two attempts per request. The run reserved up to 94 attempts, with a 30-second HTTP operation timeout and a two-second initial retry backoff. The recorded runtime was Python 3.12.3, Azure Identity 1.27.1, HTTPX 0.28.1, and Pydantic 2.12.5. The manifest records the published Global Standard pricing basis. Deployment region and billed cost could not be verified from the saved evidence.

The original manifest, journal, and summary were read without modification. An offline recomputation from the journal and manifest matched the saved aggregate summary. The runner compared valid named answers, paired labels by question and case, and measured full group wall time in EXP-006. The [protocol](phase1b.md) and [methodology](../experimental-methodology.md) describe the metrics and controls.

## Operational summary

All 47 planned requests returned valid results. The journal recorded 47 attempts, zero retries, zero failures, 5,844 input tokens, and 59 output tokens. Usage was reported for every attempt. At the configured rate of USD 0.042 per million input tokens and USD 0 per million output tokens, the estimated cost was **USD 0.000245448**. The run contains no billing statement. [Microsoft pricing announcement](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877)

| Experiment | Observation | What the run supports |
| --- | --- | --- |
| EXP-001 | 8/8 valid typed responses across the scheduled inputs. All four image requests favored red over blue. | H1 has operational evidence for the tested inputs and deployment. |
| EXP-002 | 3/3 matching pairwise selections and zero observed variance in the logged choice probabilities. | H2 has descriptive support on one repeated input. |
| EXP-003 | 2/2 matching comparisons against the original order and zero observed variance for every option. | No position effect was detected for these permutations on this input. H3 remains open. |
| EXP-004 | 3/3 matching comparisons against the first English prompt. Reported probabilities varied slightly. | H4 has evidence of probability movement on this item, with no observed selection flips. |
| EXP-005 | Forced choice abstained in 0/4 cases, the external threshold in 2/4, and the explicit option in 3/4. | H5 has descriptive support on these four scenarios. |
| EXP-006 | 9/9 matching discretized answers against sequential calls and 9/9 against parallel calls. Batch used fewer requests, fewer input tokens, and lower observed median group time. | H6 has descriptive support on one shared context. |

H7 and H8 require later comparisons and remain unevaluated. Operational success means the adapter received and validated a typed response. Accuracy requires comparison with independently labeled data. Agreement describes consistency among observed answers.

### Option-order evidence

The manifest records the following orders. Each original journal entry had status `ok` and a request hash that matched its manifest entry. The three hashes were distinct. Rebuilding the plan reproduced all three hashes. An offline HTTPX capture of the adapter serialization reproduced the manifest order for each case. The live journal stores payload hashes, so this check establishes client-side submission and does not expose how the service internally ordered the options.

| Variant | Client-side order | Selected class |
| --- | --- | --- |
| Original | billing, technical, account | billing |
| Permutation 1 | billing, account, technical | billing |
| Permutation 2 | account, billing, technical | billing |

### Image evidence

Each image contained a red square on a white background. The journal records the positive and negative color probes separately. These responses match the expected colors in addition to satisfying the HTTP and response contract. This is a single synthetic image with two encodings and two reference conventions. The run included no image-absent control and yields no estimate of general visual accuracy.

| Encoding and reference | P(red), rounded | P(blue), rounded |
| --- | ---: | ---: |
| PNG, Microsoft Learn syntax | 0.962334 | 0.000746 |
| PNG, announcement placeholder | 0.932711 | 0.000637 |
| JPEG, Microsoft Learn syntax | 0.955899 | 0.000453 |
| JPEG, announcement placeholder | 0.949851 | 0.000417 |

### Abstention and batching

For the insufficient-information case, forced choice returned `technical` with selected probability 0.926450, above the 0.70 threshold. The alternate request selected `cannot_determine` with probability 0.994269, matching the intended behavior for this scenario. The two variants presented different option sets.

| Mode | Groups | Requests | Input tokens | Output tokens | Median group ms | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sequential | 3 | 9 | 1,059 | 9 | 720.26 | 0.000044478 |
| Parallel | 3 | 9 | 1,059 | 9 | 474.81 | 0.000044478 |
| Batch | 3 | 3 | 600 | 9 | 238.88 | 0.000025200 |

The batched groups used 459 fewer input tokens, a reduction of 43.34% relative to either individual-call mode. Group medians describe three measurements per mode and include client scheduling and journal writes. The evidence does not isolate a latency cause or support statistical equivalence, determinism, calibration, or a production safety claim.
