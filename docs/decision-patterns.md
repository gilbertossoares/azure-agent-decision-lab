# Proposed decision patterns

These names describe architecture proposed by the Azure Agent Decision Lab.

## Decision Contract Pattern

Represent a semantic judgment as typed evidence. Preserve the original System One response alongside normalized fields when available. A selected class, its probability, and provider confidence have different meanings. Keep a continuous rubric score and its distribution together. Report the most probable ordinal class only when the maximum is unique. Define any operational conversion from an ordinal score explicitly in the consuming workflow. [Microsoft Foundry score semantics](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision#use-score-for-ranking-and-grading), [System One confidence reference](https://docs.typesafe.ai/confidence)

## Decision Abstention Pattern

Give the model an explicit `cannot_determine` option when a forced answer would be misleading. Treat that selection as abstention before applying a threshold. Configure an external threshold separately by scenario and question type, with a named metric and a disposition for missing evidence. For a binary proposition with a negative decision, use the complement of the reported truth probability when the selected-class probability is the intended metric. Validate thresholds on a labeled holdout set.

## Decision Cascade Pattern

Send a request to the primary provider. Route only unanswered or unresolved questions to the next configured stage. Preserve the evidence and reason from each stage, retain accepted answers, and cap depth at a declared number of provider calls. A rule-first strategy can bypass semantic inference when a deterministic rule covers the case. The experiment design should measure fallback frequency, attempt costs, and any extra time spent in the cascade.

## Policy Separation Pattern

Let the workflow present an action and its parameters to an independent authorization policy. Configure the allowlist, required parameters, and privilege rules outside the provider. Supply verified approval through a trusted workflow input. A decision outcome and a policy verdict remain separate so the trace can record an accepted judgment alongside a denial. The lab examples invoke a local simulated tool only after both gates pass.

## Shared-Context Decision Batching Pattern

Batch named questions when they use the same state and the provider supports joint requests. Preserve question names and typed answers so workflows can route individual decisions. In a cascade, batch only the unresolved questions with the same state. Measure request count, group latency, usage, and case-level agreement against individual calls before adopting batching for a workload. See the [Phase 1B observations](experiments/phase1b-results.md).
