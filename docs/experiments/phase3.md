# Phase 3 — Dataset construction and experimental protocol

Phase 3 builds the candidate dataset, review and release workflow, and the protocol for subsequent evaluation. The [dataset card](../dataset-card.md) records observed construction counts. The [evaluation protocol](../evaluation-protocol.md) defines the three planned tracks, comparison references, margins, metrics, and run controls. The [Phase 1B report](phase1b-results.md) provides the prior exploratory context.

## Current evidence and review state

There are 600 candidates across four scenarios and 80 semantic families. The reproducible preview has 300 development, 150 calibration, and 150 held-out cases, with zero overlap of case IDs, declared families, or normalized exact inputs. The class and difficulty margins are approximate because families stay intact. No human review or adjudication has been recorded. No approved release, benchmark outputs, model training on these candidates, or calibration fit were produced.

## Optional Azure OpenAI adapter smoke tests

The adapter uses Azure OpenAI v1 Chat Completions, Structured Outputs when supported, and local response validation. The smoke suite covers a valid structured Boolean and Choice response, normalized fields, token usage, latency, and rejection of a deliberately corrupted local copy of a live completion. A separate optional case checks native service refusal when a maintainer provides an approved synthetic fixture expected to trigger refusal in that deployment. The default unit suite uses mocks for refusal and invalid schema paths. [Structured Outputs](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs), [Azure OpenAI content filtering](https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/default-safety-policies)

Use an existing deployment. The settings are separate from the Microsoft Decision smoke suite.

```bash
az login
export PHASE3_OPENAI_ENDPOINT="https://your-resource.openai.azure.com"
export PHASE3_OPENAI_DEPLOYMENT="your-existing-structured-outputs-deployment"
python -m pytest tests/integration/test_generative_smoke.py --run-generative-azure -q
```

Set `PHASE3_OPENAI_AUTH_MODE=api_key` and inject `PHASE3_OPENAI_API_KEY` to use API key authentication. To run the optional refusal case, configure `PHASE3_OPENAI_REFUSAL_STATE` with a maintainer-approved synthetic fixture and use `-k configured_refusal` with the same opt-in flag. Refusal is deployment dependent. The suite skips that case without a fixture. Azure calls can incur charges. Phase 3 did not run these tests live.

## Before Phase 4

Complete real candidate review and resolve recorded disagreements. Inspect near duplicates, language quality, stratum coverage, and the sampling plan. Freeze and verify a reviewed dataset release. Freeze model identities, prompts, rule and policy versions, threshold selection rules, pricing, and deployment feasibility in the run manifest. Validate the generative adapter on the intended deployments with explicit opt-in. Do not interpret narrow samples or descriptive margins as proof of noninferiority.
