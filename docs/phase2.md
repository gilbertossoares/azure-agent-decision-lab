# Phase 2 — Decision engine and providers

## Run the examples

Install from the repository root with `python -m pip install -e '.[dev]'`. This example suite uses synthetic data, an in-memory scikit-learn fixture, and mock HTTP transports by default.

```bash
python -m azure_agent_decision_lab.phase2 rules
python -m azure_agent_decision_lab.phase2 microsoft
python -m azure_agent_decision_lab.phase2 classical
python -m azure_agent_decision_lab.phase2 abstention
python -m azure_agent_decision_lab.phase2 threshold
python -m azure_agent_decision_lab.phase2 cascade
python -m azure_agent_decision_lab.phase2 policy-denial
python -m azure_agent_decision_lab.phase2 batch
python -m azure_agent_decision_lab.phase2 rule-first
python -m azure_agent_decision_lab.phase2 generative
```

To send a synthetic example to a configured Azure deployment, use `--live` explicitly. Configure `AZURE_ENDPOINT`, `DEPLOYMENT_NAME`, and credentials as in the [deployment guide](../README.md#configure-an-existing-deployment). Select the matching resource root and deployment for each provider. The generative adapter calls the Azure OpenAI v1 Chat Completions endpoint and supports Entra ID or API-key mode. Select `--json-mode` explicitly for deployments that support JSON mode instead of Structured Outputs. Both modes validate the result locally. [Azure OpenAI Structured Outputs](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs), [Azure OpenAI JSON mode](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/json-mode)

```bash
python -m azure_agent_decision_lab.phase2 microsoft --live
python -m azure_agent_decision_lab.phase2 batch --live
python -m azure_agent_decision_lab.phase2 generative --live
```

The Phase 1 CLI retains its documented live example behavior. Phase 2 uses its separate opt-in command. The examples' tool invocations remain simulated in both modes.

## Provider capabilities

| Provider | Noul | Choice | Ordinal Score | Shared-context questions | Images | Probabilities |
| --- | --- | --- | --- | --- | --- | --- |
| Microsoft Decision | Truth probability | Selected label and distribution | Continuous score and distribution | One HTTP request | PNG/JPEG assets | Service-reported; optional provider confidence is a separate field |
| Deterministic rules | Boolean rule output | Rule label | Unsupported | Local evaluation against shared state | Unsupported | Unavailable |
| Classical ML | Binary classifier | Multiclass classifier | Unsupported | One fitted classifier per requested question, shared state | Unsupported | Logistic regression `predict_proba`; no calibration step |
| Azure OpenAI generative | Boolean output | Label constrained to options | Unsupported | One chat completion | Unsupported in this adapter | Unavailable; no probability or self-rated confidence solicitation |

For System One, the engine preserves the returned score and distribution. Microsoft documents the score as a probability-weighted average over zero-based rubric indices. The mode is derived separately when there is a unique maximum. For Choice, selected probability is the entry for the returned class. The engine preserves any separate provider confidence as reported and makes no assumption about the deployed service's formula beyond the documented semantics. [Microsoft Foundry decision guide](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision), [System One confidence reference](https://docs.typesafe.ai/confidence)

## Train and persist the classical baseline

Prepare a separate JSON training specification with a model version and a `tasks` object keyed by question ID. Each task has `question_type` (`noul` or `choice`) and an `examples` list. Each example has `state` (text or JSON) and a `label` (JSON Boolean for Noul, string for Choice). Include at least two distinct labels per task. A Choice task's fitted classes must match the inference question's option keys. Each named task fits its own TF-IDF and logistic regression pipeline. Keep training and evaluation cases separate. [Scikit-learn model persistence](https://scikit-learn.org/stable/model_persistence.html)

```bash
python -m azure_agent_decision_lab.phase2 train \
  --training-data ./my-training-spec.json --artifact ./routing.joblib

python -m azure_agent_decision_lab.phase2 classical \
  --artifact ./routing.joblib --trust-local-artifact
```

The classical example expects a Choice task named `route` with options `billing` and `technical`. Other fitted tasks can be used via `ClassicalMLProvider.evaluate(DecisionRequest(...))`. Load only artifacts you trained or verified locally and use the same scikit-learn version as the training environment. Joblib artifacts can execute code during loading. The in-memory smoke fixture is separate from the Phase 1B cases and carries no benchmark claims. [Scikit-learn persistence security and version requirements](https://scikit-learn.org/stable/model_persistence.html#security-maintainability-limitations)

## Version classification rules

A `RuleSet` has a version and an ordered list of rules. Each rule has a stable ID, a question name, a selected class, and conditions. Conditions use nested field paths with equality or case-insensitive string containment. An empty path tests the whole state. All conditions on a rule must match. The first matching rule supplies the class, and the evidence retains all matching rule IDs. Load a versioned rules file with `RuleSet.model_validate_json(path.read_bytes())`.

## Strategy, authorization, and trace

- **Direct** calls one provider and retains its result. **Explicit abstention** recognizes configured semantic labels. Both can return abstention when the selected option expresses insufficient evidence.
- **Confidence-based** applies a scenario- and type-specific minimum to an explicitly chosen metric. Equality passes. The binary label uses the provider's Boolean prediction when available. Otherwise the workflow classifies a native Noul using the configured binary cutoff, which defaults to 0.50. Its selected probability is the reported truth probability for true and its complement for false. A threshold on proposition probability checks the truth probability in either case.
- **Cascade** forwards unresolved questions to the next stage up to `max_depth`, including the primary. Explicit abstention is terminal by default. A provider refusal requires human review. **Rule-first** accepts matching classification rules without requiring a probability and forwards no-match questions to the semantic provider.
- **Policy** checks the action allowlist first, then required parameters, then verified approval for privileged operations. Its input is the workflow's proposed action, parameters, and verified approval. The `policy-denial` example produces an accepted decision and a denied action.
- **Trace** records correlation, strategy version, provider stages, per-question criteria and reasons, fallback targets, the policy verdict, timings, usage, and estimated USD where a matching provider/model rate and usage exist. The default trace omits evidence values. Opt-in evidence uses a projected view and an explicit label allowlist. Provider results and workflow outputs may carry application data. Use the trace object for diagnostic serialization.

Client initialization, credential call timing, provider call time, decision engine time, policy time, and overall decision workflow time are distinct fields where measured. The first provider call has request number one. Later numbers identify subsequent calls on the same instance. Credential timing includes possible cache hits and does not isolate network token acquisition. Workflow time covers semantic routing and policy evaluation. These measurements do not explain any historical CLI-versus-runner latency difference.
