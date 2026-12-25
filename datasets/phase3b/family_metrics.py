"""Complement record metrics with grouped summaries and reviewed variant pairs."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import mean
from typing import Literal

from experiments.phase3.metrics import Observation, paired_family_bootstrap


@dataclass(frozen=True)
class VariantPair:
    left: str
    right: str
    relation: Literal["invariant", "contrast"]


def by_family(rows: list[Observation], variants: tuple[VariantPair, ...] = ()) -> dict:
    """Use planned records and separate semantic consistency from contrast success."""
    grouped = defaultdict(list)
    lookup = {}
    for row in rows:
        if row.case.case_id in lookup:
            raise ValueError("Family summaries require one planned record per case ID.")
        lookup[row.case.case_id] = row
        grouped[row.case.semantic_family_id].append(row)

    families = {}
    sizes = defaultdict(list)
    for key, items in sorted(grouped.items()):
        accuracy = mean(item.correct for item in items)
        families[key] = {
            "records": len(items),
            "correct": sum(item.correct for item in items),
            "accuracy": accuracy,
            "canonical_accuracy": mean(
                item.prediction_label == item.case.expected_label for item in items
            ),
            "coverage": mean(
                item.prediction is not None and item.prediction.status == "answered"
                for item in items
            ),
        }
        sizes[len(items)].append(accuracy)

    relations = {"invariant": Counter(), "contrast": Counter()}
    seen = set()
    for pair in variants:
        ids = frozenset((pair.left, pair.right))
        if len(ids) != 2 or ids in seen or not ids <= lookup.keys():
            raise ValueError("Variant links must connect distinct known records once.")
        seen.add(ids)
        left, right = lookup[pair.left], lookup[pair.right]
        if left.case.semantic_family_id != right.case.semantic_family_id:
            raise ValueError("Variant links must stay in one semantic family.")
        left_labels = {left.case.expected_label, *left.case.acceptable_labels}
        right_labels = {right.case.expected_label, *right.case.acceptable_labels}
        if (
            pair.relation == "invariant"
            and left_labels != right_labels
            or pair.relation == "contrast"
            and left_labels & right_labels
        ):
            raise ValueError("The variant relation must agree with the reviewed label sets.")
        tally = relations[pair.relation]
        tally["planned_pairs"] += 1
        if any(
            row.prediction is None or row.prediction.status not in {"answered", "abstained"}
            for row in (left, right)
        ):
            tally["unavailable_pairs"] += 1
            continue
        same = left.prediction_label == right.prediction_label
        tally["same_decision"] += same
        tally["both_correct"] += left.correct and right.correct
        tally["correct_change"] += not same and left.correct and right.correct

    return {
        "planned_records": len(rows),
        "record_accuracy": mean(row.correct for row in rows) if rows else None,
        "families": families,
        "macro_family_accuracy": mean(row["accuracy"] for row in families.values())
        if families
        else None,
        "macro_family_canonical_accuracy": mean(
            row["canonical_accuracy"] for row in families.values()
        )
        if families
        else None,
        "macro_family_coverage": mean(row["coverage"] for row in families.values())
        if families
        else None,
        "performance_by_family_size": {
            str(size): {
                "families": len(accuracy),
                "records": len(accuracy) * size,
                "macro_accuracy": mean(accuracy),
            }
            for size, accuracy in sorted(sizes.items())
        },
        "variant_pairs": {
            relation: {
                "planned_pairs": counts["planned_pairs"],
                "unavailable_pairs": counts["unavailable_pairs"],
                metric: counts[metric.removesuffix("_rate")] / counts["planned_pairs"]
                if counts["planned_pairs"]
                else None,
                "both_correct_rate": counts["both_correct"] / counts["planned_pairs"]
                if counts["planned_pairs"]
                else None,
            }
            for relation, counts in relations.items()
            for metric in (
                "same_decision_rate" if relation == "invariant" else "correct_change_rate",
            )
        },
    }


def paired_macro_family_accuracy(
    candidate: list[Observation],
    baseline: list[Observation],
    **bootstrap_settings,
) -> dict:
    source_sizes = Counter(row.case.semantic_family_id for row in candidate)

    def macro_with_multiplicity(rows: list[Observation]) -> float | None:
        # Each complete draw contributes one unit of family weight, even if drawn repeatedly.
        weight = sum(1 / source_sizes[row.case.semantic_family_id] for row in rows)
        correct = sum(row.correct / source_sizes[row.case.semantic_family_id] for row in rows)
        return correct / weight if weight else None

    return paired_family_bootstrap(
        candidate, baseline, macro_with_multiplicity, **bootstrap_settings
    )
