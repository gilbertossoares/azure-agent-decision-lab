"""Publish a reproducible candidate-only corrective bundle alongside v0.1.0."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from experiments.phase3.dataset import digest, jsonl, read_rows, split_coverage, validate
from experiments.phase3.schema import Case

from . import config
from .audit import assignments_for, build_audit
from .quality import diagnose
from .revise import VERSION, revise
from .subset import select_subset


def encode(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def legacy_issues(cases: list[Case], assignments: dict[str, str], old: dict) -> dict:
    by_id = {case.case_id: case for case in cases}
    buckets = defaultdict(list)
    for pair in old["pairs"]:
        if "cross_partition" in pair["flags"]:
            key = tuple(
                sorted(
                    (
                        by_id[pair["left"]].semantic_family_id,
                        by_id[pair["right"]].semantic_family_id,
                    )
                )
            )
            buckets[key].append(pair)
    issues = []
    for issue in old["issues"]:
        if not (pairs := buckets.get(tuple(sorted(issue["families"])))):
            continue
        routing = by_id[pairs[0]["left"]].scenario == "agent_routing"
        reason = (
            "Shared topic and template background may explain overlap; the described billing and "
            "sign-in evidence differ."
            if routing
            else "Shared Sheet B material and wording may explain overlap "
            "between separate information needs."
        )
        recommendation = (
            "Review the intended route for each report and confirm distinct facts "
            "before disposition."
            if routing
            else "Compare the original and corrected evidence, then document whether "
            "these are distinct, "
            "related, or grounds for an exclusion."
        )
        issues.append(
            {
                "id": issue["id"],
                "status": "pending_human_review",
                "families": issue["families"],
                "possible_cause": reason,
                "recommendation": recommendation,
                "pairs": [
                    {
                        "lexical": pair["lexical"],
                        "flags": pair["flags"],
                        **{
                            side: {
                                "case_id": row.case_id,
                                "family": row.semantic_family_id,
                                "partition": assignments[row.case_id],
                                "state": row.state,
                                "candidate_label": row.expected_label,
                            }
                            for side in ("left", "right")
                            if (row := by_id[pair[side]])
                        },
                    }
                    for pair in pairs
                ],
            }
        )
    return {"source_version": "0.1.0", "issues": issues}


def _carry_issues(audit: dict, historical: dict) -> None:
    by_id = {issue["id"]: issue for issue in audit["issues"]}
    audit["current_issue_count"] = len(by_id)
    audit["historical_pairs"] = []
    for archived in historical["issues"]:
        pairs = [
            {
                "left": pair["left"]["case_id"],
                "right": pair["right"]["case_id"],
                "lexical": pair["lexical"],
            }
            for pair in archived["pairs"]
        ]
        audit["historical_pairs"].extend(pairs)
        item = by_id.get(archived["id"])
        if item is None:
            item = {
                "id": archived["id"],
                "families": archived["families"],
                "count": 0,
                "priority": "review",
                "flags": [],
                "example": pairs[0],
            }
            audit["issues"].append(item)
        item["historical_pair_count"] = len(pairs)
        item["flags"] = sorted(set(item["flags"]) | {"cross_partition", "historical_v0.1.0"})
    audit["issues"].sort(key=lambda issue: issue["id"])


def bundle() -> dict[str, bytes]:
    original = read_rows(config.CANDIDATES, Case)
    old_hash = digest(config.CANDIDATES.read_bytes())
    original_preview = json.loads(config.PREVIEW.read_bytes())
    assignments = assignments_for(original, original_preview, old_hash)
    original_audit = json.loads(config.AUDIT.read_bytes())
    if original_audit["candidate_sha256"] != old_hash or original_audit["preview_sha256"] != digest(
        config.PREVIEW.read_bytes()
    ):
        raise ValueError("The source audit and v0.1.0 candidate snapshot disagree.")
    cases, changes = revise(original)
    validate(cases, candidates_only=True)
    source_families = {row.case_id: row.semantic_family_id for row in original}
    if source_families != {row.case_id: row.semantic_family_id for row in cases}:
        raise ValueError("The revision must preserve case and family membership.")
    revised_bytes = jsonl(cases)
    revised_hash = digest(revised_bytes)
    parts = {
        part: [case for case in cases if assignments[case.case_id] == part]
        for part in original_preview["assignments"]
    }
    revised_preview = encode(
        {
            "status": "candidate_preview",
            "seed": original_preview["seed"],
            "candidates_sha256": revised_hash,
            "assignments": original_preview["assignments"],
            "coverage": split_coverage(parts),
            "source_preview_sha256": digest(config.PREVIEW.read_bytes()),
        }
    )
    preview_hash = digest(revised_preview)
    current_audit = build_audit(
        cases, assignments, candidate_hash=revised_hash, preview_hash=preview_hash
    )
    historical = legacy_issues(original, assignments, original_audit)
    _carry_issues(current_audit, historical)
    subset = select_subset(
        cases, assignments, candidate_sha256=revised_hash, preview_sha256=preview_hash
    )
    comparison = {
        "status": "candidate_diagnostics_only",
        "versions": ["0.1.0", VERSION],
        "changed_case_content": sum(row["reason"] != "version_metadata_only" for row in changes),
        "change_reasons": dict(sorted(Counter(row["reason"] for row in changes).items())),
        "case_ids_preserved": True,
        "family_ids_preserved": True,
        "partition_assignments_preserved": True,
        "v0.1.0": {
            "candidate_sha256": old_hash,
            "coverage": original_audit["coverage"],
            "similarity_pairs": original_audit["pair_counts"],
            "quality": diagnose(original),
        },
        VERSION: {
            "candidate_sha256": revised_hash,
            "coverage": current_audit["coverage"],
            "similarity_pairs": current_audit["pair_counts"],
            "quality": diagnose(cases),
        },
    }
    files = {
        f"candidates/phase3-v{VERSION}.jsonl": revised_bytes,
        f"partitions/candidate-preview-v{VERSION}.json": revised_preview,
        f"partitions/review-subset-v{VERSION}.json": encode(subset),
        f"audits/phase3b-v{VERSION}.json": (
            json.dumps(current_audit, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode(),
        f"audits/comparison-v{VERSION}.json": encode(comparison),
        f"audits/historical-similarity-v{VERSION}.json": encode(historical),
        f"audits/change-log-v{VERSION}.jsonl": "".join(
            json.dumps(change, ensure_ascii=False) + "\n" for change in changes
        ).encode(),
    }
    files[f"manifests/phase3b-corrective-v{VERSION}.json"] = encode(
        {
            "status": "candidate_only",
            "version": VERSION,
            "source_version": "0.1.0",
            "reviewed_cases": 0,
            "adjudicated_cases": 0,
            "benchmark_executed": False,
            "source_sha256": {
                str(path.relative_to(config.ROOT)): digest(path.read_bytes())
                for path in (
                    config.CANDIDATES,
                    config.PREVIEW,
                    config.AUDIT,
                    config.ROOT / "manifests" / "phase3-preparation.json",
                )
            },
            "files_sha256": {name: digest(body) for name, body in files.items()},
        }
    )
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    artifacts = bundle()
    if any((args.output_root / name).exists() for name in artifacts):
        parser.error("Choose an output root with no existing corrective bundle files.")
    for name, body in artifacts.items():
        target = args.output_root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(body)


if __name__ == "__main__":
    main()
