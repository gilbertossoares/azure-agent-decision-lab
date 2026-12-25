"""Prepare a fresh split, local diagnostics, and a blind development review queue."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from experiments.phase3.dataset import SPLITS, digest, read_rows, split_coverage
from experiments.phase3.schema import Case

from . import config
from .audit import assignments_for, build_audit
from .corrective import _carry_issues, encode
from .repartition import propose
from .similarity_readiness import compare
from .subset import select_subset


def _pilot(parts: dict[str, list[Case]], *, seed: int = 317) -> list[Case]:
    rows = parts["development"]
    scenarios = sorted({row.scenario for row in rows})
    chosen: dict[str, list[Case]] = {scenario: [] for scenario in scenarios}
    criteria = (
        ("contrast", lambda row: row.variant_kind == "contrast"),
        ("ambiguous", lambda row: row.difficulty == "ambiguous"),
        ("insufficient", lambda row: row.difficulty == "insufficient"),
        ("clear", lambda row: row.difficulty == "clear"),
    )
    ids = set()
    for name, condition in criteria:
        candidates = [row for row in rows if row.case_id not in ids and condition(row)]
        if not candidates:
            raise ValueError(f"The development queue has no distinct {name} anchor.")
        picked = min(
            candidates,
            key=lambda row: (
                len(chosen[row.scenario]),
                digest(f"{seed}:{row.case_id}".encode()),
            ),
        )
        ids.add(picked.case_id)
        chosen[picked.scenario].append(picked)
    for scenario, selected in chosen.items():
        while len(selected) < 5:
            languages = {row.language for row in selected}
            classes = {row.expected_label for row in selected}
            difficulties = {row.difficulty for row in selected}
            families = {row.semantic_family_id for row in selected}
            pool = [row for row in rows if row.scenario == scenario and row.case_id not in ids]
            picked = min(
                pool,
                key=lambda row: (
                    row.language in languages,
                    row.semantic_family_id in families,
                    row.expected_label in classes,
                    row.difficulty in difficulties,
                    digest(f"{seed}:{row.case_id}".encode()),
                ),
            )
            selected.append(picked)
            ids.add(picked.case_id)
    return [row for selected in chosen.values() for row in selected]


def validate_pilot(
    manifest: dict,
    cases: dict[str, Case],
    assignments: dict[str, str],
    candidate_sha256: str,
    preview_sha256: str,
) -> tuple[str, ...]:
    ids = tuple(manifest["case_ids"])
    if (
        manifest["status"] != "candidate_blind_review_queue"
        or manifest["candidate_sha256"] != candidate_sha256
        or manifest["preview_sha256"] != preview_sha256
        or len(ids) != 20
        or len(set(ids)) != 20
        or any(assignments.get(key) != "development" for key in ids)
        or Counter(cases[key].scenario for key in ids)
        != {row.scenario: 5 for row in cases.values()}
    ):
        raise ValueError(
            "The pilot queue must match the candidate snapshot and development assignments."
        )
    return ids


def _statistics(parts: dict[str, list[Case]]) -> dict:
    coverage = split_coverage(parts)
    return {
        split: {
            **coverage[split],
            "proposed_abstentions": sum(row.expected_abstention for row in rows),
            "risk_positive_tool_gate": sum(
                row.scenario == "tool_gate" and row.expected_label == "risk" for row in rows
            ),
        }
        for split, rows in parts.items()
    }


def bundle() -> dict[str, bytes]:
    old = config.dataset_files("0.1.0")
    active = config.dataset_files("0.2.0")
    current_bytes = active.candidates.read_bytes()
    candidate_hash = digest(current_bytes)
    cases = read_rows(active.candidates, Case)
    initial = json.loads(active.preview.read_bytes())
    original = assignments_for(cases, initial, candidate_hash)
    old_parts = {
        split: [row for row in cases if original[row.case_id] == split] for split in SPLITS
    }
    proposed, metadata = propose(cases, original)
    new_assignments = {case.case_id: split for split, rows in proposed.items() for case in rows}
    subset = json.loads(active.subset.read_bytes())
    by_id = {row.case_id: row for row in cases}
    old_subset_parts = {
        split: [by_id[key] for key in ids] for split, ids in subset["assignments"].items()
    }
    preview = {
        "status": "candidate_preview",
        "plan": "readiness",
        "seed": metadata["winning_seed"],
        "candidates_sha256": candidate_hash,
        "source_preview_sha256": digest(active.preview.read_bytes()),
        "search": metadata,
        "assignments": {split: [row.case_id for row in rows] for split, rows in proposed.items()},
        "coverage": split_coverage(proposed),
    }
    preview_hash = digest(encode(preview))
    proposed_subset = select_subset(
        cases,
        new_assignments,
        candidate_sha256=candidate_hash,
        preview_sha256=preview_hash,
        evaluation_coverage=True,
    )
    new_subset_parts = {
        split: [by_id[key] for key in ids] for split, ids in proposed_subset["assignments"].items()
    }
    pilot = {
        "status": "candidate_blind_review_queue",
        "candidate_sha256": candidate_hash,
        "preview_sha256": preview_hash,
        "seed": 317,
        "method": (
            "anchor four review conditions, then diversify language, family, class and difficulty"
        ),
        "case_ids": [row.case_id for row in _pilot(proposed)],
    }
    validate_pilot(pilot, by_id, new_assignments, candidate_hash, preview_hash)
    original_audit = json.loads(old.audit.read_bytes())
    corrected_audit = json.loads(active.audit.read_bytes())
    diagnostic = compare(
        read_rows(old.candidates, Case), cases, original, original_audit, corrected_audit
    )
    review_audit = build_audit(
        cases,
        new_assignments,
        candidate_hash=candidate_hash,
        preview_hash=preview_hash,
    )
    history_path = config.ROOT / "audits/historical-similarity-v0.2.0.json"
    history = json.loads(history_path.read_bytes())
    _carry_issues(review_audit, history)

    movements = defaultdict(Counter)
    for row in cases:
        if original[row.case_id] != new_assignments[row.case_id]:
            movements[original[row.case_id]][new_assignments[row.case_id]] += 1
    before_ids = {key for ids in subset["assignments"].values() for key in ids}
    after_ids = {key for ids in proposed_subset["assignments"].values() for key in ids}
    retained = before_ids & after_ids
    report = {
        "status": "unreviewed_candidate_proposals",
        "candidate_sha256": candidate_hash,
        "hard_constraints": {
            "unique_ids": True,
            "case_count_preserved": len(cases) == len(new_assignments),
            "family_atomicity": True,
            "no_known_normalized_duplicates": True,
            "candidate_content_unchanged": True,
            "providers_used": False,
        },
        "family_and_case_movement": metadata,
        "records_moved_by_split": movements,
        "full_before": _statistics(old_parts),
        "full_after": _statistics(proposed),
        "subset_membership_change": {
            "retained_cases": len(retained),
            "retained_cases_moved": sum(original[key] != new_assignments[key] for key in retained),
            "cases_removed_from_subset": len(before_ids - after_ids),
            "cases_added_to_subset": len(after_ids - before_ids),
        },
        "subset_before": _statistics(old_subset_parts),
        "subset_after": _statistics(new_subset_parts),
        "pilot_membership": {
            "scenarios": Counter(by_id[key].scenario for key in pilot["case_ids"]),
            "languages": Counter(by_id[key].language for key in pilot["case_ids"]),
            "difficulties": Counter(by_id[key].difficulty for key in pilot["case_ids"]),
            "contains_contrast": any(
                by_id[key].variant_kind == "contrast" for key in pilot["case_ids"]
            ),
        },
    }
    objects = {
        "partitions/readiness-preview-v0.2.0.json": preview,
        "partitions/readiness-subset-v0.2.0.json": proposed_subset,
        "partitions/readiness-review-queue-v0.2.0.json": pilot,
        "audits/readiness-similarity-v0.2.0.json": diagnostic,
        "audits/readiness-comparison-v0.2.0.json": report,
        "audits/readiness-studio-v0.2.0.json": review_audit,
    }
    files = {name: encode(obj) for name, obj in objects.items()}
    files["manifests/phase3b-readiness-v0.2.0.json"] = encode(
        {
            "status": "candidate_planning_only",
            "dataset_version": "0.2.0",
            "human_reviews_created": 0,
            "source_sha256": {
                str(path.relative_to(config.ROOT)): digest(path.read_bytes())
                for path in (
                    old.candidates,
                    old.preview,
                    old.audit,
                    active.candidates,
                    active.preview,
                    active.audit,
                    active.subset,
                    history_path,
                    config.ROOT / "manifests/phase3b-corrective-v0.2.0.json",
                )
            },
            "files_sha256": {name: digest(value) for name, value in files.items()},
        }
    )
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    files = bundle()
    if any((args.output_root / name).exists() for name in files):
        parser.error("Choose an output root without this readiness bundle.")
    for name, data in files.items():
        path = args.output_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(data)


if __name__ == "__main__":
    main()
