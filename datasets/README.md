# Phase 3 dataset workflow

The [candidate file](candidates/phase3-v0.1.0.jsonl) holds proposed annotations. The [candidate preview](partitions/candidate-preview.json) contains provisional family assignments only. The [preparation manifest](manifests/phase3-preparation.json) identifies the schema, candidate, and protocol snapshots. See the [dataset card](../docs/dataset-card.md) and [guidelines](guidelines/annotation.md).

Run these commands locally from the repository root after installing the package.

```bash
python -m datasets.scripts.manage validate
python -m datasets.scripts.manage duplicates
python -m datasets.scripts.manage coverage
python -m datasets.scripts.manage export --blind --format csv --output /tmp/phase3-review.csv
python -m datasets.scripts.manage review-status
python -m datasets.scripts.manage audit-preview --preview datasets/partitions/candidate-preview.json
```

For each case, save the human judgment as an object conforming to the [annotation schema](schemas/annotation.schema.json). Include `expected_label`, `expected_abstention`, `risk_category`, evidence field names, and the rationale. Include alternatives, abstention reason, or ordinal index where applicable. Use a stable reviewer alias. The attestation is a maintainer assertion and cannot verify identity.

```bash
python -m datasets.scripts.manage review --case-id agent_routing-001-en-US \
  --reviewer reviewer-a --annotation /tmp/annotation.json --attest-human

python -m datasets.scripts.manage adjudicate --case-id agent_routing-001-en-US \
  --reviewer adjudicator-a --annotation /tmp/adjudication.json --attest-human
```

Review records are bound to the candidate content hash. A review by the same alias appends a correction. Latest judgments from separate aliases are compared on labels, applicable ordinal value, abstention, and risk category. A conflicting case stays unresolved until the disagreement is corrected or adjudicated. The append-only journal preserves prior judgments. Record approvals only after real review. One reviewer can mark a case reviewed, with no inter-annotator agreement estimate.

Materialize only resolved annotations or recreate the candidate partition preview at a new path.

```bash
python -m datasets.scripts.manage export-reviewed --output /tmp/phase3-reviewed.jsonl
python -m datasets.scripts.manage partition --output /tmp/phase3-preview.json
```

After every candidate has a resolved human annotation, freeze to a new release directory. The manifest records the seed, source hashes, partition hashes, and actual coverage. Keep the original candidate file and journal beside the release in your controlled workspace.

```bash
python -m datasets.scripts.manage freeze --output datasets/partitions/release-v0.1.0
python -m datasets.scripts.manage verify datasets/partitions/release-v0.1.0
```

The CLI validates input uniqueness and blocks unresolved releases. Record malformed or out-of-scope cases for replacement in a new candidate version before freezing. Before authorizing a benchmark, review the partition coverage and protocol prerequisites in the [Phase 3 report](../docs/experiments/phase3.md). Dataset scripts do not contact any external endpoint.

## Phase 3B review and release

Use the [Dataset Review Studio](../docs/review-studio.md) and [guideline supplement](guidelines/annotation-phase3b.md). See the [dataset audit](../docs/dataset-audit-phase3b.md) and [readiness checklist](../docs/experimental-readiness.md) for the reviewed release workflow.

To reproduce the screening locally, run the audit command below. The optional NPZ contains Unicode case_ids, a finite nonzero numeric embeddings matrix, and scalar model and dataset_sha256 strings. Build embeddings only from state text with a pinned local multilingual model and tokenizer in offline mode. The audit reads precomputed vectors from disk and performs no model download.

```bash
python -m datasets.phase3b audit --output /tmp/phase3b-audit.json
python -m datasets.phase3b audit --embeddings /path/to/local-vectors.npz \
  --output /tmp/phase3b-audit-with-embeddings.json
```

## Corrective candidate bundle

v0.2.0 standardizes Adaptive RAG state, adds four routing contrast records by revising existing cases, and keeps the original case IDs, families, and provisional partition assignments. It has no human annotations or benchmark output. The [corrective audit](../docs/dataset-audit-phase3b-corrective.md) links the new manifest, case change log, diagnostic results, and subset. To reproduce the bundle without overwriting published files:

```bash
python -m datasets.phase3b.corrective --output-root /tmp/phase3b-candidate-reproduction
```

The Studio selects v0.2.0 by default. Set PHASE3B_CANDIDATE_VERSION to 0.1.0 to use the archive with its separate journal. The 240-case filter is a review aid. The full dataset remains available.
