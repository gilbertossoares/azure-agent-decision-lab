"""Select a review-only draft by family and strata, without provider outputs."""

from collections import Counter
from functools import partial
from hashlib import sha256

from experiments.phase3.dataset import SPLITS, coverage, split_coverage
from experiments.phase3.schema import Case

SEED = 317
QUOTAS = {"development": 30, "calibration": 15, "held-out": 15}


def _strata(case: Case) -> tuple[str, ...]:
    return (
        f"class:{case.expected_label}",
        f"difficulty:{case.difficulty}",
        f"language:{case.language}",
        f"abstain:{case.expected_abstention}",
    )


def _targets(cases: list[Case], quota: int) -> dict[str, float]:
    counts = Counter(key for case in cases for key in _strata(case))
    return {key: count * quota / len(cases) for key, count in counts.items()}


def _priority(
    case: Case,
    *,
    deficits: dict[str, float],
    used: Counter,
    tie_breaks: dict[str, str],
) -> tuple[int, float, str]:
    repeats = used[case.semantic_family_id]
    gain = sum(deficits[key] for key in _strata(case))
    return (int(repeats > 0), repeats * 0.30 - gain, tie_breaks[case.case_id])


def select_subset(
    cases: list[Case],
    assignments: dict[str, str],
    *,
    candidate_sha256: str,
    preview_sha256: str,
    seed: int = SEED,
    evaluation_coverage: bool = False,
) -> dict:
    if (
        len({case.case_id for case in cases}) != len(cases)
        or {case.case_id for case in cases} != assignments.keys()
        or set(assignments.values()) != SPLITS.keys()
    ):
        raise ValueError("Selection needs unique IDs with existing partition assignments.")
    owners: dict[str, str] = {}
    for case in cases:
        split = assignments[case.case_id]
        if owners.setdefault(case.semantic_family_id, split) != split:
            raise ValueError("The full preview must keep each family in one split.")
    by_name: dict[str, list[Case]] = {name: [] for name in SPLITS}
    for scenario in sorted({case.scenario for case in cases}):
        pool = [case for case in cases if case.scenario == scenario]
        targets = _targets(pool, sum(QUOTAS.values()))
        observed = Counter()
        for split, quota in QUOTAS.items():
            rows = [case for case in pool if assignments[case.case_id] == split]
            if len(rows) < quota:
                raise ValueError(f"Not enough {scenario} candidates in {split} for {quota} cases.")
            cell_targets = _targets(rows, quota)
            coverage_floors = {}
            if evaluation_coverage and split != "development":
                coverage_floors["abstain:True"] = min(
                    5, sum(row.expected_abstention for row in rows)
                )
                if scenario == "tool_gate":
                    coverage_floors["class:risk"] = 8
            local = Counter()
            family_counts = Counter()
            tie_breaks = {
                case.case_id: sha256(f"{seed}:{case.case_id}".encode()).hexdigest() for case in rows
            }
            for _ in range(quota):
                deficits = {
                    key: (targets[key] - observed[key]) / max(1, targets[key])
                    + (target - local[key]) / max(1, target)
                    for key, target in cell_targets.items()
                }
                missing = {key for key, floor in coverage_floors.items() if local[key] < floor}
                for key in missing:
                    deficits[key] += 8
                eligible = [
                    row
                    for row in rows
                    if family_counts[row.semantic_family_id] < 6
                    or ("class:risk" in missing and row.expected_label == "risk")
                ]
                selected = min(
                    eligible or rows,
                    key=partial(
                        _priority,
                        deficits=deficits,
                        used=family_counts,
                        tie_breaks=tie_breaks,
                    ),
                )
                rows.remove(selected)
                by_name[split].append(selected)
                family_counts[selected.semantic_family_id] += 1
                keys = _strata(selected)
                local.update(keys)
                observed.update(keys)

    all_selected = [case for rows in by_name.values() for case in rows]
    families = sorted({case.semantic_family_id for case in all_selected})
    manifest = {
        "status": "candidate_review_subset",
        "candidate_sha256": candidate_sha256,
        "preview_sha256": preview_sha256,
        "seed": seed,
        "algorithm": "family-first-marginal-deficit-v1",
        "criteria": {
            "target_per_scenario": sum(QUOTAS.values()),
            "per_scenario_split_quotas": QUOTAS,
            "keep_existing_partitions": True,
            "provider_outputs_used": False,
            "order": [
                "unrepresented family first",
                "class/difficulty/language/abstention deficit with family reuse penalty",
                "SHA-256 of seed and case ID",
            ],
            "family_penalty_per_selection": 0.30,
            "family_max_when_feasible": 6,
        },
        "limitations": [
            "Candidate review aid without human approvals.",
            "Marginal balance is approximate under fixed family membership and split quotas.",
            "Smaller development and calibration samples and correlated variants limit inference.",
        ],
        "assignments": {
            split: sorted(case.case_id for case in rows) for split, rows in by_name.items()
        },
        "represented_family_ids": families,
        "family_case_counts": dict(
            sorted(Counter(case.semantic_family_id for case in all_selected).items())
        ),
        "coverage": coverage(all_selected),
        "split_coverage": split_coverage(by_name),
    }

    if evaluation_coverage:
        manifest["algorithm"] = "family-first-marginal-deficit-with-evaluation-coverage-v1"
        manifest["criteria"]["evaluation_coverage"] = {
            "expected_abstentions_per_scenario": "up to five when available",
            "tool_gate_risk_positive_target": 8,
            "deficit_boost_below_target": 8,
            "risk_target_may_exceed_family_cap": True,
        }
    return manifest


def validate_subset(
    manifest: dict, assignments: dict[str, str], *, candidate_sha256: str, preview_sha256: str
) -> frozenset[str]:
    if (
        manifest["status"] != "candidate_review_subset"
        or manifest["candidate_sha256"] != candidate_sha256
        or manifest["preview_sha256"] != preview_sha256
        or manifest["assignments"].keys() != SPLITS.keys()
    ):
        raise ValueError("The subset does not belong to this candidate preview.")
    selected = set()
    for split, ids in manifest["assignments"].items():
        for case_id in ids:
            if case_id in selected or assignments.get(case_id) != split:
                raise ValueError("Subset has a duplicate, unknown case, or shifted partition.")
            selected.add(case_id)
    return frozenset(selected)
