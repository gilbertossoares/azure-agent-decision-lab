# Phase 3B experimental readiness adjustment

The v0.2.0 candidate snapshot still has 600 cases and 80 semantic families. The readiness proposal changes partition assignments and review subset membership. All records, labels, prior previews, human review history, and Phase 1B results are preserved. The proposal is pending human review. [Readiness manifest](../datasets/manifests/phase3b-readiness-v0.2.0.json)

## Why the lexical alerts increased

The original screen flagged 13 cross-partition pairs in v0.1.0 and 240 in v0.2.0. Adaptive RAG accounted for 12 and 236, respectively. No v0.2.0 pair reached 0.88 under the original audit. The original audit compares state values and an observation-only view, which falls back to the state values when the observation field is absent. JSON keys were excluded. The partition membership was identical across the two versions.

The local ablation uses character 3–5-gram TF-IDF with sublinear term frequency and cosine similarity. Each representation uses a vocabulary fitted jointly on both snapshots. Pair eligibility is fixed by the original assignments, matching scenario and language and requiring distinct families in different partitions. Missing fields reduce the eligible-pair denominator. These scores are separate from the original screen, which fit each snapshot separately and took the maximum of its two views. [Full distributions, histograms, and 40 prioritized pairs](../datasets/audits/readiness-similarity-v0.2.0.json)

Adaptive RAG alone accounts for 3,598 eligible pairs in each complete representation. The table gives median and 99th-percentile cosine and screening counts at 0.50 and 0.88.

| Representation | v0.1.0 pairs | v0.1.0 p50 / p99 | v0.1.0 ≥.50 / ≥.88 | v0.2.0 pairs | v0.2.0 p50 / p99 | v0.2.0 ≥.50 / ≥.88 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Serialized state with keys | 3,598 | .091 / .466 | 25 / 0 | 3,598 | .263 / .740 | 258 / 0 |
| State values | 3,598 | .081 / .422 | 13 / 0 | 3,598 | .196 / .721 | 231 / 0 |
| Decision question | 3,598 | 1 / 1 | 3,598 / 3,598 | 3,598 | 1 / 1 | 3,598 / 3,598 |
| User question | — | — | — | 3,598 | .020 / 1 | 226 / 225 |
| Retrieved documents or legacy local material | 226 | 1 / 1 | 214 / 214 | 3,598 | .078 / .845 | 214 / 18 |
| Semantic fields combined | 3,598 | .049 / .489 | 0 / 0 | 3,598 | .062 / .837 | 232 / 15 |
| Conversation context and retrieval attempts | — | — | — | 3,598 | .314 / .671 | 419 / 0 |

Serializing keys raised the v0.2.0 median and added 27 pairs at 0.50 in aggregate. Shared workflow text produced 419 scores at or above 0.50 on its own. The combined question-and-document view excluded the workflow text and still flagged 232 pairs. These comparisons indicate that shared workflow wording, repeated questions, and recurring document language all contribute to the observed overlap. The decision question is a constant task instruction. Similarity for that question alone has no power to distinguish Adaptive RAG cases. The legacy local-material denominator is much smaller, which limits direct comparison with the new retrieved-document field.

The queue ranks by the higher of document and combined semantic cosine, then favors disjoint proposed answer sets for tied scores, followed by state-values cosine and stable IDs. All top 40 are Adaptive RAG pairs. Lexical overlap calls for review of the evidence, task, and family links before any duplicate decision. The four historical issues are still open, including when the reassigned families happen to share a split. Keep the diagnostic and proposed labels out of the blind annotation session. [Historical issue dossier](../datasets/audits/historical-similarity-v0.2.0.json)

## Whole-family split and review subset

The search moves or swaps entire families for 7,000 iterations per seed. It uses seeds `317, 381, 509, 613, 727, 811, 907, 1013`. Seed 317 produced the selected result. The objective prioritizes minimum global coverage and split/scenario capacity, then balances classes, difficulty, abstentions, language, family counts, and sample size. The 50/25/25 allocation is a soft target. No provider results enter the search. [Search criteria, per-seed scores, assignments, and feasibility report](../datasets/partitions/readiness-preview-v0.2.0.json)

The subset uses seed 317 and selects 30/15/15 cases per scenario. It first favors families not yet represented in each split/scenario cell, then uses class, difficulty, language, and abstention deficits. In calibration and held-out, the selector adds a deficit boost below five available expected abstentions per scenario and below eight positive Tool Gate risk cases. Positive risk variants may exceed the normal six-per-family cap to maintain coverage. This makes the subset useful for reviewing those cases. Its proportions do not estimate production prevalence, and variants within a family can be correlated. [Subset membership, coverage, and selection criteria](../datasets/partitions/readiness-subset-v0.2.0.json)

Each tuple is ordered development / calibration / held-out. Counts reflect candidate labels.

| Measure | Previous full | Proposed full | Previous subset | Proposed subset |
| --- | --- | --- | --- | --- |
| Cases | 300 / 150 / 150 | 292 / 150 / 158 | 120 / 60 / 60 | 120 / 60 / 60 |
| Families | 40 / 19 / 21 | 37 / 21 / 22 | 40 / 19 / 21 | 37 / 21 / 22 |
| Ambiguous | 60 / 0 / 0 | 30 / 15 / 15 | 19 / 0 / 0 | 11 / 4 / 4 |
| Insufficient information | 38 / 0 / 22 | 38 / 15 / 7 | 11 / 0 / 9 | 11 / 5 / 4 |
| Out of domain | 30 / 16 / 14 | 26 / 16 / 18 | 19 / 9 / 7 | 19 / 13 / 15 |
| Expected abstentions | 75 / 16 / 36 | 71 / 31 / 25 | 32 / 9 / 16 | 33 / 18 / 19 |
| Positive Tool Gate risk | 16 / 16 / 18 | 16 / 18 / 16 | 6 / 6 / 7 | 6 / 8 / 8 |
| American English | 153 / 74 / 73 | 148 / 74 / 78 | 60 / 30 / 29 | 60 / 29 / 30 |
| Brazilian Portuguese | 147 / 76 / 77 | 144 / 76 / 80 | 60 / 30 / 31 | 60 / 31 / 30 |
| Scenario/class combinations | 16 / 15 / 16 | 16 / 16 / 16 | 16 / 15 / 16 | 16 / 16 / 16 |

| Scenario | Previous full | Proposed full | Previous and proposed subset |
| --- | --- | --- | --- |
| Adaptive RAG | 70 / 39 / 41 | 71 / 43 / 36 | 30 / 15 / 15 |
| Agent routing | 75 / 39 / 36 | 77 / 34 / 39 | 30 / 15 / 15 |
| Incident priority | 79 / 34 / 37 | 72 / 37 / 41 | 30 / 15 / 15 |
| Tool Gate | 76 / 38 / 36 | 72 / 36 / 42 | 30 / 15 / 15 |

The proposal moves 48 families and their 371 records. The subset retains 155 earlier members, including 89 that follow their families to another split. It exchanges 85 members and keeps all 80 families. The comparison artifact records full counts by scenario, class, difficulty, and language, as well as the movement matrix and family IDs. [Detailed comparison](../datasets/audits/readiness-comparison-v0.2.0.json)

All 600 IDs are unique and present exactly once, with a single partition per family and no duplicate normalized inputs across partitions. Every split in the proposed full set and subset includes all four scenarios, all 16 scenario/class combinations, and both languages. Global ambiguity, insufficient information, out-of-domain cases, expected abstentions, and positive risk are represented in each split of the proposed full set and subset. The full set differs from its size targets by −8 / 0 / +8 cases.

Each scenario has one family carrying ambiguous cases, so ambiguity within a scenario cannot be present in both evaluation splits. Agent routing, incident priority, and Tool Gate also have only one family carrying insufficient-information cases. Adaptive RAG has two such families, which could cover both evaluation splits in isolation. The selected split uses one in development, one in held-out, and none in calibration. Three-way Adaptive RAG coverage for this category would require another family. Coverage for some classes is thin, such as the single low-risk Tool Gate candidate in calibration. The family search is heuristic and does not establish a global optimum.

## Blind initial review queue

The pilot contains five development cases per scenario, with nine in Brazilian Portuguese and eleven in American English. It includes four clear, two ambiguous, and three insufficient-information cases, plus at least one contrastive variant. Selection uses seed 317, anchors the requested case types, then favors diversity of language, family, class, and difficulty. The Studio withholds proposed labels and rationales until an independent annotation is recorded. [Pilot manifest](../datasets/partitions/readiness-review-queue-v0.2.0.json)

Follow the [Studio launch instructions](review-studio.md#readiness-pilot) to open the pilot. To reproduce the artifacts in a fresh directory:

```bash
python -m datasets.phase3b.readiness --output-root /path/to/new-output
```

The command uses candidate snapshots, previews, and local audits. No Azure inference, benchmark, human annotation, or dataset freeze was performed for this adjustment.
