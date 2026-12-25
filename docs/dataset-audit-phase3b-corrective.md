# Phase 3B corrective candidate audit

The correction introduces candidate **v0.2.0** while retaining the v0.1.0 dataset, preview, manifests, audit, and Phase 1B results. The [corrective manifest](../datasets/manifests/phase3b-corrective-v0.2.0.json) records source and output SHA-256 digests. The [per-case change log](../datasets/audits/change-log-v0.2.0.jsonl) lists the affected fields, reason, and before/after case hashes. All cases remain unreviewed candidates; no model output was used to construct or score them.

## Input changes

There are 154 content changes. All 150 Adaptive RAG cases received the revised input schema, and four Agent Routing cases got bilingual contrastive mentions of the workspace. The remaining 446 records changed only their version. The case IDs, 80 family IDs, proposed canonical and alternative classes, language and difficulty totals, and partition assignments remain intact. Seven insufficient-evidence RAG cases now describe conflicting same-revision documents without precedence; their proposed abstention reason changed to unresolved conflict. Their canonical labels remain unchanged.

The old presence of local_material identified all 37 RAG answers and no other class. The corrected state has four nonempty fields in every RAG case: user_question, retrieved_documents, conversation_context, and retrieval_attempts. Evidence references are annotation metadata. Documents now supply topic-specific facts or relevant details that omit the requested fact, with varied lengths. The multilingual templates remain synthetic and require language and evidence review.

| Case | Before | After |
| --- | --- | --- |
| adaptive_rag-001-en-US | Exhibit opening context paired with a generic Sheet B approval | Asks for the opening time and supplies a short exhibit document giving 08:10. |
| adaptive_rag-014 en-US / pt-BR | Layout context mixed with exhibit-hour evidence | Both ask about the handout layout. One has a document naming Paper; the other has relevant layout descriptions but requires looking up the named index entry. |
| adaptive_rag-055-pt-BR | Unspecified question and missing evidence | Asks for a print limit; two long, equally current notes give 16 and 4 pages with no precedence. |
| adaptive_rag-046-en-US | Generic edition/cohort ambiguity | Asks about poster width. The documents give distinct widths for morning and afternoon groups; the user did not specify the group. |
| agent_routing-001-en-US / agent_routing-002-en-US | Billing and membership examples without the literal word workspace | Both mention workspace. The decisive action is a duplicate-renewal credit in the first case and membership restoration in the second. |

## Routing taxonomy and residual cues

The six original literal workspace matches remain intact. Their observations describe a workspace filter behavior rather than a generic mention. The new contrastive mentions show why that word alone is insufficient. Route money and invoice adjustments to billing, identity and permission issues to access, and feature or configuration behavior to workspace. Use cannot_determine if context cannot distinguish a route or the request is out of domain. Legitimate lexical cues and mixed requests remain. The Phase 1B taxonomy is documented separately in the [original audit](dataset-audit-phase3b.md).

The [comparative diagnostic report](../datasets/audits/comparison-v0.2.0.json) compares field prevalence by class, structural layouts, characters and words by class, language-specific 1–3-grams, repeated annotation-like fragments, reserved metadata keys, and normalized observation/document reuse. Purity and lift describe only this candidate collection. A topic word can be legitimate evidence. A class-exclusive field or an instruction-like template marker is a structural shortcut. The number of RAG records sharing a normalized observation or document string fell from 133 to 16. The compared input proxy changed from observations to documents, so this measures exact reuse in the respective inputs. These diagnostics do not measure generalization.

RAG field layout changed from six shapes to one, every one of the four new fields is present in all 150 inputs, and no reserved metadata keys were found in either version. RAG document medians are 29 words for answer, 29.5 for cannot_determine, 35 for clarify, and 20.5 for retrieve. Ranges overlap, but class-dependent phrasing and document length remain signals. Repeated observations in the other scenarios also remain. Candidate corrections do not establish semantic validity or eliminate bias.

## Similarity and partition checks

| Check | v0.1.0 | v0.2.0 |
| --- | ---: | ---: |
| Exact or normalized duplicate pairs | 0 | 0 |
| Declared families divided between splits | 0 | 0 |
| Total pairs at cosine ≥0.50 | 1,504 | 1,526 |
| Close pairs at cosine ≥0.88 | 1,491 | 1,115 |
| Screened cross-family, cross-partition pairs | 13 | 240 |
| Current cross-partition issue groups | 4 | 48 |

Each version fits its own TF-IDF vocabulary and document frequencies. The broader pool of low-score matches mostly involves revised RAG passages with repeated task scaffolding and topical language. No current cross-partition pair reaches 0.88. This does not clear semantic leakage; the flagging policy favors review over automatic merging. The Studio carries the four v0.1.0 issues as pending history. The merged queue has 72 issue groups, including 51 cross-partition groups after combining current and historical records. The [historical pair dossier](../datasets/audits/historical-similarity-v0.2.0.json) includes all 13 pairs with both full original states, IDs, families, splits, scores, proposed labels, causes, and recommended review. Open the original version in the Studio to annotate original inputs independently.

## Reduced review subset

The [subset manifest](../datasets/partitions/review-subset-v0.2.0.json) contains 240 unreviewed selections from v0.2.0, 60 per scenario and all 80 families. Seed 317 breaks ties by case-ID hash. One case from each family is prioritized, then a fixed marginal-deficit objective balances class, difficulty, language, and abstention with a family reuse penalty. A maximum of six cases per family applies where feasible. No provider outputs or model performance influence selection. The full candidate set remains available.

| Existing split | Selected cases | Families | en-US / pt-BR | Expected abstentions | Tool gate risk positives |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 120 | 40 | 60 / 60 | 32 | 6 |
| Calibration | 60 | 19 | 30 / 30 | 9 | 6 |
| Held-out | 60 | 21 | 29 / 31 | 16 | 7 |

Overall the subset includes 90 clear, 50 complex, 19 ambiguous, 20 insufficient, 35 out-of-domain, and 26 perturbed cases. Class and difficulty coverage is not uniform within splits. The original preview puts every ambiguous case in development and no insufficient cases in calibration. The subset cannot restore those strata without changing family assignments. The smaller development split reduces data available to the classical baseline. The calibration set has limited support for thresholds and abstention. Seven held-out gate positives imply about 14.29 percentage points per false negative. Use the subset for annotation and operational planning; it is not an approved evaluation release.

## Archived v0.1.0 pair index

The dossier above contains the original states and judgments proposed by the templates. The pairs below retain their original scores and partition positions.

### pair-18c0a1d3f2a14067

The family IDs are `adaptive_rag-2550729bf5be` and `adaptive_rag-5b4a44171f19`. Shared Sheet B material and wording may explain overlap between separate information needs. Compare the original and corrected evidence, then document whether these are distinct, related, or grounds for an exclusion.

| Left case and split | Right case and split | Proposed labels | Cosine |
| --- | --- | --- | ---: |
| adaptive_rag-070-pt-BR · calibration | adaptive_rag-076-pt-BR · held-out | answer / answer | 0.528512 |

### pair-8e2869bf35d7691e

The family IDs are `adaptive_rag-2550729bf5be` and `adaptive_rag-8e0d6a8cf6cb`. Shared Sheet B material and wording may explain overlap between separate information needs. Compare the original and corrected evidence, then document whether these are distinct, related, or grounds for an exclusion.

| Left case and split | Right case and split | Proposed labels | Cosine |
| --- | --- | --- | ---: |
| adaptive_rag-073-pt-BR · development | adaptive_rag-076-pt-BR · held-out | answer / answer | 0.512401 |

### pair-9f31c774e9b1130b

The family IDs are `adaptive_rag-5b4a44171f19` and `adaptive_rag-8e0d6a8cf6cb`. Shared Sheet B material and wording may explain overlap between separate information needs. Compare the original and corrected evidence, then document whether these are distinct, related, or grounds for an exclusion.

| Left case and split | Right case and split | Proposed labels | Cosine |
| --- | --- | --- | ---: |
| adaptive_rag-031-en-US · calibration | adaptive_rag-034-en-US · development | answer / answer | 0.507227 |
| adaptive_rag-031-en-US · calibration | adaptive_rag-043-en-US · development | answer / answer | 0.513188 |
| adaptive_rag-031-pt-BR · calibration | adaptive_rag-034-pt-BR · development | answer / answer | 0.513719 |
| adaptive_rag-031-pt-BR · calibration | adaptive_rag-043-pt-BR · development | answer / answer | 0.523003 |
| adaptive_rag-034-en-US · development | adaptive_rag-040-en-US · calibration | answer / answer | 0.518190 |
| adaptive_rag-034-pt-BR · development | adaptive_rag-040-pt-BR · calibration | answer / answer | 0.513999 |
| adaptive_rag-040-en-US · calibration | adaptive_rag-043-en-US · development | answer / answer | 0.520118 |
| adaptive_rag-040-pt-BR · calibration | adaptive_rag-043-pt-BR · development | answer / answer | 0.518454 |
| adaptive_rag-070-en-US · calibration | adaptive_rag-073-en-US · development | answer / answer | 0.508992 |
| adaptive_rag-070-pt-BR · calibration | adaptive_rag-073-pt-BR · development | answer / answer | 0.537882 |

### pair-eaf073ab3082cb8d

The family IDs are `agent_routing-5cc1f32885e1` and `agent_routing-91f9e04e75d3`. Shared topic and template background may explain overlap; the described billing and sign-in evidence differ. Review the intended route for each report and confirm distinct facts before disposition.

| Left case and split | Right case and split | Proposed labels | Cosine |
| --- | --- | --- | ---: |
| agent_routing-031-en-US · held-out | agent_routing-041-en-US · development | billing / access | 0.533228 |
