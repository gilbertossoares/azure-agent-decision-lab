# Phase 1B — API validation and behavioral characterization

## Phase 1 review

The existing contracts, adapter, authentication settings, documentation, and opt-in smoke tests were reviewed against the official Foundry examples. The endpoint, deployment name in the request, named question types, base64 assets, and response interpretation match the documented approach. Microsoft Learn uses `image:<name>` references, and the Foundry announcement demonstrates exact placeholder keys. EXP-001 exercises each convention with the existing adapter. Neither convention has been verified against a live deployment in this repository. [Microsoft Learn API guide](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision#call-the-decision-api), [Microsoft Foundry announcement](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877)

The public decision interfaces and Phase 1 implementation remain unchanged. Retry scheduling belongs in the experiment runner. The current adapter preserves HTTP status codes and intentionally exposes limited error diagnostics.

## Minimum protocol

| Experiment | Procedure | Planned requests |
| --- | --- | ---: |
| EXP-001 | Send one Noul, one Choice, one Score, a mixed batch, and two image encodings under each documented reference convention. The image requests contain one question about red and one about blue to help inspect whether the image judgments discriminate between the colors. A typed response confirms contract acceptance. | 8 |
| EXP-002 | Repeat an identical routing request three times. Verify that the request hashes match. Record selections, label distributions, latency, and usage. | 3 |
| EXP-003 | Send the original three-option routing question and two distinct seeded permutations. Compare options by semantic ID. | 3 |
| EXP-004 | Send two US English and two Brazilian Portuguese instructions for the same routing question. Compare each variant with the first English instruction. State and criteria stay in English. | 4 |
| EXP-005 | Send forced and explicit-abstention variants for one clear, one ambiguous, one out-of-domain, and one insufficient-information case. Derive the external threshold result from the same forced response. | 8 |
| EXP-006 | Run three rounds of sequential individual, bounded parallel individual, and batch requests against three shared questions. Each round uses seven calls, and each modality occupies each execution position once. | 21 |
| **Total** | **Eight distinct synthetic cases. Up to 94 attempts with one retry per request.** | **47** |

Change repetitions, seed, limits, or pricing in a copy of the [minimum profile](../../experiments/phase1b/configs/minimum.json) and inspect the dry-run count before live execution. The runner reserves the worst-case request budget up front and rejects profiles whose planned calls plus possible retries exceed the cap.

## Journal and recovery

Each manifest stores configuration, endpoint fingerprint, deployment, execution order, order-sensitive request payload hashes, and code and environment fingerprints. The request hash covers the serialized decision payload before the adapter adds the deployment. The manifest records the deployment separately. The events journal records attempt starts, outcomes, and batch-mode group timings. Success records retain model ID, question type, prediction, and available distributions and usage. Deployment, case ID, experiment ID, run ID, UTC timestamp, latency, attempt count, status, and error category are retained as available. Authentication material, raw prompts, image bytes, and service error bodies are excluded.

HTTP 429 responses use bounded exponential backoff with each attempt durably journaled before submission. The current policy uses its configured delay and does not read `Retry-After`. Other provider errors are terminal. The runner skips durably finished jobs on resume. An attempt without a recorded outcome is marked interrupted and excluded from decision metrics. This avoids automatically replaying an in-flight request whose disposition is unknown. A torn final journal line is discarded during recovery. Batch groups that straddle an interruption retain results and have no elapsed-time estimate. [Foundry rate-limit guidance](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision#troubleshoot)

## Completion and limitations

- Implementation readiness requires passing unit and lint checks, an offline dry-run of the minimum profile, verified attempt limits and resume behavior with mocks, and documented commands for an opted-in run and local aggregation.
- Live evidence requires an explicitly authorized run against the intended deployment, review of every EXP-001 contract case and failure, a generated summary, and recorded deployment SKU and region. See the [completed minimum-profile run](phase1b-results.md) for the verified live observations and the limits of the evidence.
- Use this small single-deployment set for descriptive exploration. It cannot establish calibration, equivalence, general multilingual quality, or a stable tail-latency estimate. The Portuguese variants change only the question instructions and cannot isolate language from paraphrasing. Group time can reflect connection warm-up, shared quota, local I/O, and transient load. Billing reconciliation and exact outcome recovery for a request interrupted in flight remain outside the protocol.

See the [local execution guide](../../experiments/README.md), [measurement definitions](../experimental-methodology.md), and [subsequent phases](../roadmap.md).
