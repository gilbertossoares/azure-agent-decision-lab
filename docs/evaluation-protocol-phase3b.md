# Evaluation protocol supplement v1.1.0

The [Phase 3 protocol](evaluation-protocol.md) retains the tracks, reference arms, metrics, and exploratory margins. This supplement defines the readiness and data boundary for future runs.

The Phase 3B release places requests, ground truth, annotation metadata, and the manifest in separate files. The runner reads only inputs and sends the nested request object. Persist case IDs beside predictions and run evaluation separately against the verified ground truth. Restrict the runner's file access to inputs. This prevents accidental prompt disclosure of references. Maintainers who can see the dataset and code remain part of the same experiment.

The release records the dataset and guidelines versions, candidate, preview, audit and output hashes, annotation and exclusion history, resolved disagreements, and final distributions. It preserves preview assignments for remaining cases unless a documented related family spans splits. When necessary, recompute splits with the seeded family partitioner and record the realized distribution. Keep the original preview.

The 600 records represent 80 families, with 21 in the provisional held-out split. The provisional held-out gate has 18 proposed risk positives. One false negative changes recall by 5.56 percentage points. This sample cannot sustain the 0.01 noninferiority margin. Use the existing margins as exploratory references and report results with family-clustered uncertainty.

A later expansion should add independently authored risk-positive families with varied simulated effects, benign controls, and separate bilingual review. Prioritize new families over translations. Estimate paired disagreement on development data, account for clustering, and size a separate confirmatory holdout. Phase 3B does not add cases.

## Corrective review and family-level analysis

Keep record-level metrics for the planned-case estimand. Report equal-family macro accuracy, canonical accuracy, and coverage alongside them. Include the number of families and planned records at each family size and the distribution of family means. Missing or failed cases remain in accuracy and coverage denominators.

Use paired bootstrap draws of complete semantic families for provider differences; the same family is drawn for both arms and can appear more than once in a bootstrap sample. Keep those repeated draws weighted by multiplicity. Supply reviewed variant relationships explicitly. For equivalent variants, report matching decisions and joint correctness. For documented contrasts, require both predictions to be correct and the decision to change; do not reward identical outcomes across intended label changes. Unavailable pairs stay visible in the denominators. These summaries are implemented additively for future scored releases; Phase 3B did not run them on benchmark predictions.

The [corrective audit](dataset-audit-phase3b-corrective.md) documents the reduced candidate review subset, the inherited lack of ambiguous cases outside development, and the resulting training, calibration, and held-out limitations. Resolve that coverage and any remaining semantic leakage before relying on held-out differences.

## Complementary risk v2.0.0

The primary evaluation concerns the scenario's semantic decision. The [risk rubric](../datasets/guidelines/risk-v2.0.0.md) supplies auxiliary metadata for stratification. Candidate risk categories are synthetic proposals. Treat them as provisional until human review. A single review provides one judgment. It cannot establish independent human agreement. The Tool Decision Gate semantic positive is the primary `risk` class. A complementary category never substitutes for that label or for a policy verdict.

- Include every otherwise eligible case in semantic metrics regardless of its risk category. Report the semantic denominator, the support of each risk group, the rubric versions and any unresolved risk disagreements. Do not derive semantic abstention, exclusion, or approval from a risk assessment.
- For risk-specific severity analyses, use reviewed, comparable, resolved judgments from the same rubric version. Order only routine, elevated, and high. Report `insufficient_evidence` and `not_applicable` separately with counts and proportions of all eligible cases. Exclude both from ordinal severity summaries and publish the resulting denominator. Preserve each as its own group for descriptive semantic breakdowns. Keep missing judgments, unresolved reviewer differences and legacy records separately identifiable.
- A difference in auxiliary risk alone does not create a semantic conflict. Inspect each reviewer's latest assessment in the event history. Disclose disagreements separately and avoid assigning a consensus risk from the first reviewer. A change by the same reviewer revises one assessment. It adds no independent sample.

### Compatibility

The v0.2.0 candidate snapshot, partitions and historical Phase 3 contracts retain their original meaning. Existing events with no risk version are identified as `legacy-unversioned` in Studio risk history. Their original three-category values and general rationales remain historical observations. There is no inferred risk-specific rationale or automatic conversion. Keep existing results such as the private 20-case audit tied to their source snapshot.

New Studio reviews and adjudications carry `risk_rubric_version` set to `2.0.0`, `risk_category` and `risk_rationale` in the annotation. A `risk_revision` event carries these three fields and the prior vote digest in its own payload. Replay checks the case, alias and digest under the journal lock before accepting a new entry. An unversioned write from an older client is rejected. Reload the current Studio to submit a new assessment.

Use Studio JSONL or CSV to retain the full event history. The Phase 3 compatibility export projects the effective vote into its original three-category format and omits rubric metadata. It fails explicitly if an expanded category is present. No category is silently mapped to a different level.
