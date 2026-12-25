# Experimental methodology

The research question is whether a dedicated semantic decision model can reduce latency and cost while retaining decision quality in agentic systems. Phase 1B is a descriptive pilot for the Microsoft-Decision-1.1 API and its response behavior. It establishes a protocol and an observable execution path for later comparisons. The model answers the question, the workflow controls the process, and policy authorizes the action.

## Hypotheses

| ID | Hypothesis | Evidence stage |
| --- | --- | --- |
| H1 | The deployed API returns typed answers for the documented primitives, mixed batches, and supported image formats. | Phase 1B, EXP-001 |
| H2 | Identical requests within a deployment tend to produce the same decision, with measurable variation in reported probabilities. | Phase 1B, EXP-002 |
| H3 | Changing only option position can change the selected option or distribution. | Phase 1B, EXP-003 |
| H4 | Semantically equivalent question wording, including Portuguese and English variants, can change the decision or distribution. | Phase 1B, EXP-004 |
| H5 | Explicit and external-threshold abstention occur more frequently on challenging inputs than on clear inputs. | Phase 1B, EXP-005 |
| H6 | Batching reduces request count and may reduce wall time and input tokens while preserving decisions relative to individual calls. | Phase 1B, EXP-006 |
| H7 | A dedicated decision model improves the quality, latency, and cost trade-off versus generative, classical ML, and deterministic baselines at a prespecified quality tolerance. | Later benchmarks with held-out data |
| H8 | Selective escalation in a hybrid architecture improves the quality and cost trade-off under a separately enforced action policy. | Later hybrid and workflow benchmarks |

The pilot estimates descriptive effects and records denominators and failures. Later benchmarks should preregister the quality tolerance, comparison baselines, data split, sample size, and uncertainty estimates before claiming noninferiority or generalizing effects.

## Inputs, controls, and repeats

The eight cases are entirely synthetic and cover agent routing, a tool decision gate, incident prioritization, and context sufficiency. The image is a synthetic status marker encoded as PNG and JPEG. Use this exploratory set for protocol development only. Use independently sourced, labeled data for final evaluation. [Synthetic cases](../experiments/phase1b/cases/synthetic.jsonl)

Keep the deployment, version identity as reported by the service, provider, region/SKU, profile, and synthetic case text fixed within a run. Record the actual SKU and region with any published analysis. Retain the run manifest and journal together. Choice distributions are aligned by semantic option ID. Score levels retain the submitted rubric order. The wording intervention changes the question instructions while holding state and criteria fixed. The batching intervention holds the questions and state fixed and rotates modality order in blocks of three rounds.

## Measurement and missing data

- **Agreement and prediction flips.** Compare discretized decision labels among valid pairs. Choice uses the returned label. For comparisons involving Noul and Score, use a Noul cutoff of 0.5 and round a Score to the nearest rubric index, with halves rounded up. These rules are analysis conventions. The journal retains the raw Noul probability and fractional score.
- **Probability variance.** Calculate population variance for each semantic option across available observations, with at least two observations per label. Noul has a single yes probability. EXP-002 uses all unordered pairs. EXP-003 and EXP-004 compare each variant with the respective original. Repeated comparisons sharing an observation are dependent.
- **Abstention.** Compare a forced answer, the explicit `cannot_determine` option, and an external threshold applied to the probability of the selected forced label. A value strictly below the configured threshold, 0.70 in the minimum profile, counts as an external abstention. Report rates overall and by input stratum.
- **Latency.** Report successful request latency and whole-group elapsed time separately. Group time includes local scheduling, persistence, and any retry waits; client request time includes authentication and response validation. Compute P50 and P95 with linear interpolation between sorted observations. Report the number of observations. Groups split by interruption have unavailable elapsed time.
- **Usage and cost.** Sum service-reported counts once per request attempt. Record how many attempts supplied each count. Multiply each priced token count by its configured unit price. Estimates based on incomplete coverage are subtotals. A zero price requires no corresponding token count to estimate its contribution. These figures estimate cost and carry no billing information. Pricing for the minimum profile uses Microsoft's published Global Standard announcement rates in USD. [Microsoft pricing announcement](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877)
- **Pairing and failures.** Compare each successful batch group with successful individual groups from the same case and round. Include token or cost deltas only when both modalities have complete coverage for that metric. Report failures and retries alongside summaries. Missing observations yield null values or an omitted comparison where a matched group is unavailable.

This pilot evaluates behavioral consistency. Accuracy, calibration, and production thresholds require labeled holdout data. Logged model probabilities express model judgments. They carry no authority to execute actions.

## Phase 2 preparation for later comparisons

Phase 2 adds provider baselines and workflow instrumentation. It does not provide a training corpus, held-out evaluation split, calibration fit, or comparative benchmark. The Phase 1B rounding rule remains part of that pilot's agreement analysis. Phase 2 preserves continuous scores and ordinal distributions for downstream policies. Synthetic unit fixtures exercise behavior and artifact persistence without measuring model quality.

A later comparison should freeze question semantics, class labels, datasets, strategy configuration, pricing provenance, and model versions. Measure provider calls, fallback rates, policy outcomes, and end-to-end workflow time. Treat absent probabilities as unavailable and evaluate calibration only for providers with meaningful probability outputs. Record initialization and first-call timing separately from subsequent calls using the trace. See the [Phase 1B run report](experiments/phase1b-results.md) and [Phase 2 instrumentation](phase2.md#strategy-authorization-and-trace).

## Phase 3 protocol and dataset

Phase 3 specifies three independent tracks for provider quality, decision strategies, and architecture efficiency. The paired evaluation uses reviewed cases and family-clustered intervals. Train on development, fit thresholds on calibration, and reserve held-out data for the scheduled evaluation. The [evaluation protocol](evaluation-protocol.md) fixes denominators, exploratory margins, references, and a sensitivity analysis for sample size. The [dataset card](dataset-card.md) describes the candidate collection and review status.
