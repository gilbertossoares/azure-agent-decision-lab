"""Search for a candidate split using only family structure and proposed strata."""

import math
import random
from collections import Counter, defaultdict

import numpy as np

from experiments.phase3.dataset import SPLITS, audit_partitions, validate
from experiments.phase3.schema import Case

SEEDS = (317, 381, 509, 613, 727, 811, 907, 1013)
STEPS = 7000
REQUIRED_SCENARIO_COUNTS = (30, 15, 15)


def _features(case: Case) -> tuple[str, ...]:
    return (
        "cases",
        f"scenario/{case.scenario}",
        f"class/{case.scenario}/{case.expected_label}",
        f"difficulty/{case.difficulty}",
        f"scenario_difficulty/{case.scenario}/{case.difficulty}",
        f"language/{case.language}",
        f"scenario_language/{case.scenario}/{case.language}",
        *(("expected_abstention",) if case.expected_abstention else ()),
        *(("contrast",) if case.variant_kind == "contrast" else ()),
    )


def _weight(key: str) -> float:
    return {
        "cases": 8,
        "families": 3,
        "scenario": 4,
        "class": 2,
        "difficulty": 2,
        "scenario_difficulty": 0.5,
        "language": 3,
        "scenario_language": 1,
        "expected_abstention": 3,
        "contrast": 1,
    }[key.split("/")[0]]


def _requirements(totals: Counter) -> dict[str, tuple[int, int, int]]:
    requirements = {
        key: (1, 1, 1)
        for key in totals
        if key.startswith(("difficulty/", "language/"))
        or key in {"expected_abstention", "class/tool_gate/risk"}
    }
    requirements.update(
        {key: REQUIRED_SCENARIO_COUNTS for key in totals if key.startswith("scenario/")}
    )
    if "class/tool_gate/risk" in totals:
        requirements["class/tool_gate/risk"] = (8, 8, 8)
    if "contrast" in totals:
        requirements["contrast"] = (1, 0, 0)
    return requirements


def propose(
    cases: list[Case],
    original: dict[str, str],
    *,
    seeds: tuple[int, ...] = SEEDS,
    steps: int = STEPS,
) -> tuple[dict[str, list[Case]], dict]:
    """Deterministic multi-start annealing over family moves and family swaps."""
    validate(cases, candidates_only=True)
    if not seeds or steps < 1 or set(original) != {case.case_id for case in cases}:
        raise ValueError(
            "Search requires complete original assignments, seeds and a positive step count."
        )
    groups = defaultdict(list)
    for case in sorted(cases, key=lambda row: row.case_id):
        groups[case.semantic_family_id].append(case)
    original_groups = {}
    split_names = tuple(SPLITS)
    for family, rows in groups.items():
        owners = {original[row.case_id] for row in rows}
        if len(owners) != 1 or not owners <= SPLITS.keys():
            raise ValueError("The original preview does not preserve family membership.")
        original_groups[family] = split_names.index(next(iter(owners)))

    families = sorted(groups)
    count_rows = [
        Counter(key for row in groups[family] for key in _features(row)) for family in families
    ]
    for row in count_rows:
        row["families"] = 1
    totals = sum(count_rows, Counter())
    keys = sorted(totals)
    features = np.array([[row[key] for key in keys] for row in count_rows], dtype=np.int32)
    target = np.outer(tuple(SPLITS.values()), [totals[key] for key in keys])
    weights = np.array([_weight(key) for key in keys]) / np.maximum(target, 4)
    requirements = _requirements(totals)
    floors = np.array([requirements.get(key, (0, 0, 0)) for key in keys]).T
    all_classes = np.array([key.startswith("class/") for key in keys])
    split_rare = np.array(
        [
            key.startswith("scenario_difficulty/")
            and key.rsplit("/", 1)[-1] in {"ambiguous", "insufficient", "out_of_domain"}
            for key in keys
        ]
    )

    def cost(counts: np.ndarray) -> float:
        delta = counts - target
        unmet = np.maximum(floors - counts, 0).sum()
        uncovered_classes = (counts[:, all_classes] == 0).sum()
        rare_gaps = (counts[1:, split_rare] == 0).sum()
        return float(
            10000 * unmet + 35 * uncovered_classes + 14 * rare_gaps + (delta**2 * weights).sum()
        )

    base = [original_groups[family] for family in families]
    winner, winning_cost, winning_seed = base, math.inf, None
    costs = {}
    for seed in seeds:
        rng = random.Random(seed)
        current = base.copy()
        if seed != seeds[0]:
            rng.shuffle(current)
        counts = np.zeros_like(target, dtype=np.int32)
        for index, owner in enumerate(current):
            counts[owner] += features[index]
        score = local_best = cost(counts)
        if score < winning_cost:
            winner, winning_cost, winning_seed = current.copy(), score, seed

        for step in range(steps):
            left = rng.randrange(len(families))
            owner = current[left]
            right = rng.randrange(len(families)) if rng.random() < 0.50 else None
            destination = current[right] if right is not None else (owner + rng.randrange(1, 3)) % 3
            if destination == owner:
                continue
            adjustment = features[left] if right is None else features[left] - features[right]
            counts[owner] -= adjustment
            counts[destination] += adjustment
            candidate = cost(counts)
            temperature = 22 * (1 - step / steps) ** 2 + 0.08
            if candidate <= score or rng.random() < math.exp((score - candidate) / temperature):
                current[left] = destination
                if right is not None:
                    current[right] = owner
                score = candidate
                local_best = min(local_best, score)
                if score < winning_cost:
                    winner, winning_cost, winning_seed = current.copy(), score, seed
            else:
                counts[owner] += adjustment
                counts[destination] -= adjustment
        costs[str(seed)] = round(local_best, 8)

    proposed: dict[str, list[Case]] = {name: [] for name in SPLITS}
    for family, part in zip(families, winner, strict=True):
        proposed[split_names[part]].extend(groups[family])
    for rows in proposed.values():
        rows.sort(key=lambda row: row.case_id)
    audit_partitions(proposed)

    affected = {
        family for family, old, new in zip(families, base, winner, strict=True) if old != new
    }
    observed = {
        split: Counter(feature for row in rows for feature in _features(row))
        for split, rows in proposed.items()
    }
    unmet = [
        {"feature": key, "split": part, "target_minimum": cap, "observed": observed[part][key]}
        for key, quotas in requirements.items()
        for part, cap in zip(split_names, quotas, strict=True)
        if observed[part][key] < cap
    ]
    if unmet:
        raise ValueError(f"No validated assignment meeting global coverage was found: {unmet}")

    feasibility = []
    for key in keys:
        if not key.startswith(("scenario_difficulty/", "class/")):
            continue
        carriers = sum(row[key] > 0 for row in count_rows)
        uncovered = [part for part in SPLITS if not observed[part][key]]
        if uncovered:
            feasibility.append(
                {
                    "feature": key,
                    "carrier_families": carriers,
                    "missing_splits": uncovered,
                    "all_splits_infeasible": carriers < len(SPLITS),
                    "both_evaluation_splits_infeasible": carriers < 2,
                }
            )

    return proposed, {
        "algorithm": "family-move-and-swap-multistart-annealing-v1",
        "seeds": list(seeds),
        "steps_per_seed": steps,
        "winning_seed": winning_seed,
        "objective_by_seed": costs,
        "objective": round(winning_cost, 8),
        "criteria": {
            "size_targets": SPLITS,
            "feature_weights": {key: _weight(key) for key in keys},
            "coverage_floors": requirements,
            "floor_shortfall_penalty": 10000,
            "class_gap_penalty": 35,
            "calibration_and_held_out_difficulty_gap_penalty": 14,
            "reported_known_duplicate_policy": (
                "reject duplicate normalized inputs; lexical alerts unresolved"
            ),
        },
        "families_moved": len(affected),
        "records_moved": sum(len(groups[key]) for key in affected),
        "moved_family_ids": sorted(affected),
        "unmet_global_coverage": unmet,
        "stratum_gaps": feasibility,
    }
