# Experimental readiness checklist

## Dataset and release

- [ ] Review all included records and resolve disagreements or record reasoned exclusions. Review the four cross-partition similarity issues and any new family links.
- [ ] Verify linguistic quality, application of the rubric, and shortcut effects. Version source changes and retain earlier journals and previews.
- [ ] Produce and verify a separated Phase 3B release. The legacy Phase 3 freeze format cannot be supplied to the Phase 3B scorer.
- [ ] Review final coverage and run manifests. Pin deployments, quotas, pricing, prompts, models, policies, seeds, metrics, and threshold and calibration rules before a benchmark.

```bash
python -m datasets.phase3b freeze --output datasets/partitions/release-v0.1.0 --confirm-release
python -m datasets.phase3b verify datasets/partitions/release-v0.1.0
```

After a future runner has persisted predictions, score them in a separate process.

```bash
python -m datasets.phase3b score-saved datasets/partitions/release-v0.1.0 \
  --split held-out --predictions /path/to/predictions.jsonl
```

## Generative deployment smoke tests

- [ ] Choose independent economy and higher-capacity deployments and verify model version, actual region and SKU, endpoint, access, and Structured Outputs support.
- [ ] Run the independent synthetic smoke suite for each profile. Check valid structured outputs, normalized fields, usage, latency, and the provider-reported model ID. Pin the deployment's configured version separately.
- [ ] Check refusal with a maintainer-approved synthetic fixture. Without that fixture the refusal test skips. The schema error test deliberately corrupts a local copy of a live completion to exercise the adapter's validator.

The documented model versions below are examples using GPT-4.1-mini and GPT-4.1 where available. Configure actual deployment names and expected service IDs.

```bash
az login
export PHASE3B_OPENAI_ECONOMY_ENDPOINT="https://your-economy-resource.openai.azure.com"
export PHASE3B_OPENAI_ECONOMY_DEPLOYMENT="your-existing-economy-deployment"
export PHASE3B_OPENAI_ECONOMY_MODEL_VERSION="2025-04-14"
export PHASE3B_OPENAI_ECONOMY_EXPECTED_MODEL_ID="replace-with-service-reported-id"

export PHASE3B_OPENAI_CAPACITY_ENDPOINT="https://your-capacity-resource.openai.azure.com"
export PHASE3B_OPENAI_CAPACITY_DEPLOYMENT="your-existing-capacity-deployment"
export PHASE3B_OPENAI_CAPACITY_MODEL_VERSION="2025-04-14"
export PHASE3B_OPENAI_CAPACITY_EXPECTED_MODEL_ID="replace-with-service-reported-id"

python -m pytest tests/integration/test_generative_smoke.py --run-generative-azure \
  --generative-profile economy -q
python -m pytest tests/integration/test_generative_smoke.py --run-generative-azure \
  --generative-profile capacity -q
```

For API keys, set the corresponding _AUTH_MODE to api_key and inject _API_KEY. To exercise a native refusal, set the profile's _REFUSAL_STATE and add `-k configured_refusal` to the appropriate command. [Azure OpenAI Structured Outputs and model versions](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs#supported-models) · [Azure model availability](https://learn.microsoft.com/en-us/azure/ai-foundry/foundry-models/concepts/models-sold-directly-by-azure)

## Microsoft-Decision-1.1 batching

| Dimension | Documented | Observed or pending |
| --- | --- | --- |
| State and context | Text or JSON state; catalog context about 32.767k tokens | Deployment-specific effective token ceiling unmeasured. |
| Question count | One or more typed questions against shared state | Phase 1B accepted up to three. Maximum per request remains unverified. |
| Payload | Request structure and asset representations are documented | No authoritative Decision 1.1 maximum HTTP body size was located. Verify deployment and gateway limits. |
| Concurrency | Deployment capacity and allocated quota constrain throughput | Phase 1B used two-way parallelism successfully. Maximum concurrency remains unverified. |
| Rate | Published Tier 1–6 rates span 2.16M–15M TPM and 2,160–15,000 RPM | Confirm the deployment allocation, region, and SKU. |
| Images | PNG/JPEG, both dimensions 280–1,568 px, and up to eight rendered image occurrences per question | Phase 1B exercised 320×320 images. No image boundary was measured. The new probe is text-only. |

[Foundry model catalog](https://ai.azure.com/catalog/models) · [Decision API guide](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision) · [Foundry quotas](https://learn.microsoft.com/en-us/azure/ai-foundry/foundry-models/quotas-limits) · [Microsoft image guidance](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877)

- [ ] Preview the bounded probe. With the intended Decision deployment configured, opt into one small sequence at a time. The probe allows at most four sequential requests and stops on the first error. It does not retry. The byte count excludes the deployment name and does not measure tokens.
- [ ] Record successful cells and errors alongside the deployment identity, SKU, quota, and version. A successful cell demonstrates feasibility, not a service ceiling. Investigate failures before adjusting the future matrix.

```bash
python -m datasets.phase3b.probe --questions 1 4 8
python -m datasets.phase3b.probe --questions 1 4 8 --live
```

Phase 3B performed no live probing, generative smoke call, benchmark, or release freeze.
