# Dataset card — Phase 3 candidate collection v0.1.0

## Status and intended use

The collection contains 600 bilingual synthetic candidates for decision-provider evaluation. All proposed labels come from local templates and await human review. Use this version to inspect coverage, review labels, and plan a benchmark. The Phase 1B exploratory cases and live outputs were not used. No real users, customers, systems, or account data are represented.

| Scenario | Candidates | Families | Proposed canonical class counts |
| --- | ---: | ---: | --- |
| Agent Routing | 150 | 20 | billing 52, access 34, workspace 34, cannot_determine 30 |
| Tool Decision Gate | 150 | 17 | low_risk 55, risk 50, cannot_determine 45 |
| Incident Prioritization | 150 | 23 | routine 28, limited 27, major 42, critical 23, cannot_determine 30 |
| Adaptive RAG | 150 | 20 | answer 37, retrieve 42, clarify 49, cannot_determine 22 |

Each scenario contains 75 US English and 75 Brazilian Portuguese cases. Difficulty counts per scenario are 60 clear, 30 complex, 15 ambiguous, 15 insufficient, 15 out of domain, and 15 perturbed. Adaptive RAG treats some missing source content as a valid retrieval opportunity when a concrete source is available. Tool Decision Gate resolves irreconcilable descriptions by abstaining. The perturbations use inert text, misspellings, and formatting variations in fictitious scenarios.

## Construction and partitions

The generator varies fictional contexts and decisive observations in each scenario. It groups translated, paraphrased, perturbed, and contrastive cases. Cases with the same underlying authored observation remain together across contexts and difficulty strata. Canonical classes, alternatives, supplied evidence, and risk tags are candidate annotations. The collection has no reference probabilities. See the [schemas](../datasets/schemas) and [annotation guidelines](../datasets/guidelines/annotation.md).

The seed-317 preview assigns 300 cases to development, 150 to calibration, and 150 to held-out test, with 40, 19, and 21 family groups, respectively. Exact normalized duplicate and family leakage checks pass. Family constraints prevent perfect balance on every stratum. The [preview](../datasets/partitions/candidate-preview.json) records all marginal deviations and contains candidate IDs only. This preview has no release status.

## Limitations

Template recurrence and clue structure can reward lexical matching. The English and Portuguese text can reflect translation artifacts and has no external language validation. A contrast pair can combine a language change with a small factual intervention. The family audit covers declared relationships and exact normalized input duplicates. Human review must still identify latent semantic duplicates and assess disagreements. The dataset offers limited independent coverage and does not characterize live production populations. Use separate, reviewed, independently collected data for deployment or confirmatory claims.

## Phase 3B audit

The [candidate audit](dataset-audit-phase3b.md) documents lexical similarity, family diversity, shortcuts, and open review issues. The original candidate annotations and assignment preview remain available. Use the [Studio guide](review-studio.md) for manual review and the [readiness checklist](experimental-readiness.md) before freezing a release.
