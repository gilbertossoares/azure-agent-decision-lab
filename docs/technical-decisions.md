# Technical decisions

| Decision | Rationale and trade-off |
| --- | --- |
| Use synchronous HTTPX against the documented Foundry endpoint. | Keeps the adapter small and makes wire behavior testable with `MockTransport`. Each request has HTTPX operation timeouts. Authentication has its own Azure Identity lifecycle. |
| Use Entra by default and API keys only in explicit API-key mode. | The same provider supports local Azure CLI credentials and managed identity. A failed Entra attempt surfaces as an authentication error. |
| Keep provider selection and deployment settings outside `DecisionRequest`. | The same named questions and input can be supplied to future providers. The result records both the configured deployment and resolved model for traceability. |
| Validate requested question and answer types, names, options, and levels. | Invalid or partial responses surface as errors. The adapter preserves the model's numeric values and accepts extra response fields for additive service changes. |
| Use the text-based question schemas shown by Microsoft Learn. | Microsoft Learn drives the Azure request shape. The System One reference supplements the response schema for per-option and per-level probabilities, score legends, and token fields. Confidence, legends, and usage are preserved when supplied. [Foundry guide](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision), [System One reference](https://docs.typesafe.ai/api/system-one) |
| Surface failed requests after a single HTTP attempt. | The caller can account for every inference request and set its own retry policy, including how to handle rate limits. |
| Keep live smoke tests opt-in. | Local development can test the request and response contract without credentials. Deployment verification uses an existing Azure resource and explicitly enables live calls. |

Image decoding, dimensions, references, and service quotas are validated by Foundry. The client checks the declared format and base64 encoding. Phase 1 covers direct inference and can run independently of Foundry Evaluations.

## Phase 2 decisions

| Decision | Rationale and trade-off |
| --- | --- |
| Add a provider-neutral evidence interface while retaining the Phase 1 response types. | System One callers keep their original contracts. Baselines can emit a valid class without a probability, and the engine can preserve score, distribution, and source identities. |
| Require a named threshold metric per scenario and question type. | Truth probability, selected-class probability, and provider confidence drive different workflows. Missing evidence has an explicit disposition. |
| Forward only unresolved questions and bound cascade depth. | The original context and accepted evidence remain available, while follow-on calls stay bounded. Refusals go to human review. |
| Use an independent authorization engine with verified approvals. | Model evidence and policy verdicts remain separately testable and observable. |
| Validate generative results in both strict-schema and JSON modes. | Structured Outputs constrain supported deployments. Local validation checks names, types, and class membership even in JSON mode. [Azure OpenAI Structured Outputs](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs) |
| Require callers to explicitly trust local ML artifacts. | The joblib format preserves the fitted pipeline and requires a matching scikit-learn version. Its deserializer is suitable for trusted artifacts. |
| Serialize a redacted trace by default. | Stage reasons and timings remain inspectable without publishing prompts, transport bodies, approval parameters, deployment names, or unapproved answer labels. |
