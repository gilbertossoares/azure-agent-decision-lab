# Phase 3B candidate audit

The audit inspected all 600 records, the schemas, annotation guidelines, dataset card, preview, preparation manifest, and protocol. The [audit artifact](../datasets/audits/phase3b.json) lists every family, split margin, flag, similarity pair, and audit issue. It records package versions, thresholds, and source hashes. The original Phase 3 data and Phase 1B results are preserved.

| Scenario | Candidates | Families | Proposed canonical counts |
| --- | ---: | ---: | --- |
| Agent Routing | 150 | 20 | billing 52, access 34, workspace 34, cannot_determine 30 |
| Tool Decision Gate | 150 | 17 | low_risk 55, risk 50, cannot_determine 45 |
| Incident Prioritization | 150 | 23 | routine 28, limited 27, major 42, critical 23, cannot_determine 30 |
| Adaptive RAG | 150 | 20 | answer 37, retrieve 42, clarify 49, cannot_determine 22 |

Each scenario has 75 en-US and 75 pt-BR records, with 60 clear, 30 complex, and 15 each ambiguous, insufficient, out of domain, and perturbed. Forty-five cases have defensible alternatives. Of 127 expected abstentions, 52 cite insufficient evidence, 60 an out-of-domain request, and 15 an unresolved conflict. Eight Adaptive RAG cases with insufficient information propose retrieval because the input identifies a source.

Families have 1–20 cases, with median 6.5. Thirty-two families have two cases and four are singletons. Every family reuses one normalized decisive observation in each language represented. Four families contain contrasting proposed classes, one per scenario. The variation of fictional settings therefore provides limited independent semantic diversity.

| Preview split | Cases | Families | Routing | Tool gate | Incident | RAG |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 300 | 40 | 75 | 76 | 79 | 70 |
| Calibration | 150 | 19 | 39 | 38 | 34 | 39 |
| Held-out | 150 | 21 | 36 | 36 | 37 | 41 |

## Prioritized findings

| Priority | Observation | Review focus |
| --- | --- | --- |
| High | The local_material field appears in all 37 Adaptive RAG answer candidates and in no other class. Several unrelated topics reuse the same Sheet B material. | Check whether the material applies to each information need. Version source corrections if needed. |
| High | Thirteen low-cosine matches cross families and splits, in four open issues. Twelve are Adaptive RAG matches with shared material or boilerplate. One Agent Routing match has disjoint candidate labels. | Disposition is required before release. The routing pair describes a duplicate charge and a sign-in problem, respectively, so the labels are plausibly different. This initial inspection has no annotation status. |
| High | The held-out Tool Decision Gate has 18 proposed positives for risk. | Review positives individually. Expand by independent risk-positive families for confirmatory work. |
| Medium | Six en-US routing candidates contain the literal canonical word workspace. The background and formatting_note fields mark complex and perturbed templates. Overall, 201 cases contain a structural template signal. | Review whether meaningful evidence remains after ignoring template cues. |
| Medium | Thirty-two pt-BR cases are declared typo variants and use repeated spaces. No non-NFC state was detected in either language. | Review naturalness, cross-language equivalence, and meaning preservation. Both sets of 300 cases still need human language review. |

All 600 cases validate structurally. That check leaves applicability and correctness of the proposed labels open. Inspect the ambiguous, insufficient, out-of-domain, perturbed, risk, and multiple-label groups first.

## Similarity and leakage

Exact payload duplicate pairs and normalized exact duplicate pairs both number zero. No declared family crosses partitions. Local character TF-IDF computed cosine on the state and observation-only channels. At 0.88 there are 1,491 close pairs, all within families. The 0.50 screening threshold yields 1,504 pairs, including the 13 cross-partition matches. None of those cross-partition matches reached the 0.96 high-cosine blocker. The four issues remain unresolved. Lexical overlap does not establish a semantic duplicate. Local multilingual embeddings were not supplied, and unseen paraphrases or translation leakage remain possible.

## Agent Routing taxonomy

The Phase 1B routing example used billing, technical, and account, adding cannot_determine in its abstention intervention. Phase 3 uses billing, access, workspace, and cannot_determine. The rubric places identity, membership, and role problems in access and workspace behavior or configuration in workspace. The definitions support a narrower decomposition for the fictional tasks. No standalone justification for the rename was found. This audit preserves the classes and treats the two taxonomies separately for analysis. [Phase 1B fixture](../experiments/phase1b/cases/synthetic.jsonl) · [Phase 3 rubric](../datasets/guidelines/annotation.md#agent-routing)
