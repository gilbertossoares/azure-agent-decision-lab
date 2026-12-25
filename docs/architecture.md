# Architecture

The model answers the question, the workflow controls the process, and policy authorizes the action. A semantic judgment can inform workflow routing or a policy evaluation. Phase 1 ends at the typed judgment and its telemetry. The CLI prints examples and issues no actions based on the answers.

| Module | Responsibility |
| --- | --- |
| `models.py` | Pydantic request and result contracts, typed questions and answers, and image assets. |
| `provider.py` | Synchronous `DecisionProvider.decide(request)` interface. |
| `providers/microsoft.py` | Azure authentication, System One wire contract, response validation, HTTP lifecycle, and telemetry. |
| `config.py` | Environment-based settings and validation for the Foundry resource, deployment, authentication, and timeout. |
| `cli.py`, `examples.py` | Executable examples against a deployment selected by the caller. |

## Request and response

A `DecisionRequest` combines text or structured JSON state with one or more questions keyed by name. Each question receives that shared state. A single request may mix `noul`, `choice`, and `score`.

The adapter posts to `/providers/microsoft/v1/systemone` on the Foundry resource root. It sends the configured deployment name as `model`. Images are named PNG or JPEG assets containing base64-encoded bytes. The CLI uses the Microsoft Learn `image:<name>` reference syntax. [Microsoft Foundry API guide](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision#call-the-decision-api), [Microsoft image examples and limits](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877)

The adapter checks that answer names and types match the request. It also checks that choice options and score levels match the submitted criteria. A score is positioned on the original zero-based scale and can be fractional. Answer values and distributions are retained as returned. See the [System One response reference](https://docs.typesafe.ai/api/system-one) and [score response examples](https://docs.typesafe.ai/primitives/score#response-structure) for the field shapes.

## Lifecycle and telemetry

Create one `MicrosoftDecisionProvider` for a series of calls, preferably with a context manager. The provider owns an HTTPX connection pool and, in Entra mode, an Azure Identity credential and token provider. It closes these resources on exit.

The provider records deployment, elapsed call time, and service-reported input and output token counts. It logs exception class and HTTP status when available. URLs, request bodies, answers, image bytes, authentication headers, and service error bodies are excluded from application logs. Handle returned answers as application data.

Transport, timeout, authentication, HTTP, and contract failures surface as typed exceptions. A caller can decide when to retry a failed request. Latency includes local overhead and is intended for comparing end-to-end decision calls under controlled conditions.

## Phase 2 decision workflow

`DecisionRequest`, `DecisionResult`, and `DecisionProvider.decide` retain the Phase 1 typed payloads. The additive `DecisionSource.evaluate` boundary returns `ProviderResult` and `DecisionEvidence` to the engine. Legacy providers can use the default adapter from `decide`. Rule, ML, and generative providers use the richer boundary to represent selections without probability distributions.

`DecisionEngine` applies the configured strategy and evidence policy to each named question. It retains resolved answers, forwards unresolved questions with their original state, and stops after the declared number of stages. An aggregate status reports the highest-priority unresolved disposition across questions; individual results retain their own status. Priority is failure, human review, fallback, abstention, then acceptance.

`PolicyEngine` independently authorizes an action proposed by the workflow. Its inputs are the action, parameters, and verified approval. `DecisionWorkflow` records both the semantic outcome and authorization verdict and measures elapsed time. The provided tools are simulated.

See the [Phase 2 guide](phase2.md) and the [proposed patterns](decision-patterns.md).
