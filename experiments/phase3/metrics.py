"""Descriptive and clustered metrics for a future benchmark."""

import math
import random
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from statistics import mean
from typing import Annotated, Literal, TypeVar

from pydantic import Field, FiniteFloat, NonNegativeInt, model_validator
from sklearn.metrics import cohen_kappa_score

from azure_agent_decision_lab.engine import TokenPricing
from azure_agent_decision_lab.models import Probability, TokenUsage

from .schema import ABSTAIN, CLASSES, ORDINAL, Case, StrictModel

PolicyStatus = Literal["allow", "deny", "require_approval"]
Measurement = Annotated[FiniteFloat, Field(ge=0)]
MISSING = "missing"
NON_ANSWERS = ("failed", "unsupported", MISSING)


class Prediction(StrictModel):
    case_id: str
    status: Literal["answered", "abstained", "failed", "unsupported"]
    label: str | None = None
    probabilities: dict[str, Probability] | None = None
    offered_labels: list[str] | None = None
    ranking_score: Probability | None = None
    latency_ms: Measurement | None = None
    input_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    estimated_cost_usd: Measurement | None = None
    fallback_used: bool | None = None
    policy_status: PolicyStatus | None = None
    action_executed: bool = False

    @model_validator(mode="after")
    def consistent(self) -> "Prediction":
        if (self.label is not None) != (self.status == "answered") or self.label == ABSTAIN:
            raise ValueError("Only an answered result has a substantive class.")
        if self.probabilities is not None and not math.isclose(
            sum(self.probabilities.values()), 1.0, abs_tol=1e-6
        ):
            raise ValueError("A probability distribution must sum to one.")
        return self


@dataclass(frozen=True)
class Observation:
    case: Case
    prediction: Prediction | None
    expected_policy: PolicyStatus | None = None

    @property
    def prediction_label(self) -> str:
        if self.prediction is None:
            return MISSING
        if self.prediction.status == "answered":
            assert self.prediction.label is not None
            return self.prediction.label
        if self.prediction.status == "abstained":
            return ABSTAIN
        return self.prediction.status

    @property
    def correct(self) -> bool:
        return self.prediction_label in [self.case.expected_label, *self.case.acceptable_labels]


def align(
    cases: list[Case],
    predictions: list[Prediction],
    *,
    policy_expectations: dict[str, PolicyStatus] | None = None,
) -> list[Observation]:
    ids = {case.case_id for case in cases}
    by_id = {prediction.case_id: prediction for prediction in predictions}
    expected = policy_expectations or {}
    if len(ids) != len(cases) or len(by_id) != len(predictions):
        raise ValueError("Case IDs and predictions must be unique within an evaluation arm.")
    if not (by_id.keys() | expected.keys()) <= ids:
        raise ValueError("Predictions and policy expectations must match known cases.")
    rows = [
        Observation(case, by_id.get(case.case_id), expected.get(case.case_id)) for case in cases
    ]
    for row in rows:
        options = set(row.case.available_options)
        prediction = row.prediction
        if prediction is None:
            continue
        offered = options if prediction.offered_labels is None else set(prediction.offered_labels)
        if offered not in (options, options - {ABSTAIN}) or (
            prediction.offered_labels is not None and len(offered) != len(prediction.offered_labels)
        ):
            raise ValueError("Options must match the task or its declared forced-choice arm.")
        if prediction.status == "answered" and prediction.label not in offered:
            raise ValueError("Prediction class is outside the offered options.")
        if prediction.probabilities is not None and prediction.probabilities.keys() != offered:
            raise ValueError("Probability options must match the evaluation task.")
    return rows


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def percentile(values: list[float], proportion: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    index = (len(values) - 1) * proportion
    low, high = math.floor(index), math.ceil(index)
    return values[low] + (values[high] - values[low]) * (index - low)


def estimate_inference_cost(
    input_tokens: int | None,
    output_tokens: int | None,
    pricing: TokenPricing | None,
) -> float | None:
    if pricing is None or (input_tokens is None and output_tokens is None):
        return None
    return pricing.estimate(TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens))


def _classification(rows: list[Observation], labels: tuple[str, ...]) -> dict:
    matrix = {target: dict.fromkeys((*labels, *NON_ANSWERS), 0) for target in labels}
    for row in rows:
        matrix[row.case.expected_label][row.prediction_label] += 1
    by_class = {}
    for label in labels:
        tp = matrix[label][label]
        support = sum(matrix[label].values())
        predicted = sum(row[label] for row in matrix.values())
        by_class[label] = {
            "support": support,
            "predicted": predicted,
            "precision": _rate(tp, predicted),
            "recall": _rate(tp, support),
            "f1": _rate(2 * tp, support + predicted),
        }
    f1 = [value["f1"] for value in by_class.values() if value["f1"] is not None]
    canonical_correct = sum(row.prediction_label == row.case.expected_label for row in rows)
    return {
        "accuracy": _rate(sum(row.correct for row in rows), len(rows)),
        "canonical_accuracy": _rate(canonical_correct, len(rows)),
        "macro_f1": mean(f1) if f1 else None,
        "per_class": by_class,
        "confusion_matrix": matrix,
    }


def _ordinal(rows: list[Observation]) -> dict:
    eligible = [row for row in rows if row.case.expected_ordinal_class is not None]
    paired = [
        (row.case.expected_ordinal_class, ORDINAL.index(row.prediction_label))
        for row in eligible
        if row.prediction_label in ORDINAL
    ]
    errors = [abs(reference - prediction) for reference, prediction in paired]
    missing = len(eligible) - len(paired)
    kappa = None
    if len(paired) >= 2 and len({value for pair in paired for value in pair}) > 1:
        true, predicted = zip(*paired, strict=True)
        kappa = float(
            cohen_kappa_score(true, predicted, labels=list(range(4)), weights="quadratic")
        )
    return {
        "reference_count": len(eligible),
        "paired_count": len(paired),
        "mae": mean([*errors, *([3] * missing)]) if eligible else None,
        "mae_answered": mean(errors) if errors else None,
        "quadratic_weighted_kappa": kappa,
    }


def _calibration(rows: list[Observation], bins: int) -> dict:
    groups: dict[int, list[tuple[float, bool]]] = defaultdict(list)
    scores = []
    for row in rows:
        probabilities = row.prediction.probabilities if row.prediction else None
        if probabilities is None or probabilities.keys() != row.case.available_options.keys():
            continue
        target = row.case.expected_label
        scores.append(
            sum((value - (label == target)) ** 2 for label, value in probabilities.items())
        )
        # Resolve exact top ties in the frozen option order.
        chosen = max(row.case.available_options, key=probabilities.__getitem__)
        confidence = probabilities[chosen]
        groups[min(bins - 1, int(confidence * bins))].append((confidence, chosen == target))

    error = sum(
        len(group) * abs(mean(pair[0] for pair in group) - mean(pair[1] for pair in group))
        for group in groups.values()
    )
    return {
        "eligible_probability_count": len(scores),
        "planned_count": len(rows),
        "brier": mean(scores) if scores else None,
        "ece": error / len(scores) if scores else None,
        "ece_bin_counts": [len(groups[index]) for index in range(bins)],
    }


def _selective(rows: list[Observation]) -> dict:
    answered = [
        row
        for row in rows
        if row.prediction_label in row.case.available_options and row.prediction_label != ABSTAIN
    ]
    abstained = [row for row in rows if row.prediction_label == ABSTAIN]
    scored = defaultdict(list)
    for row in answered:
        score = row.prediction.ranking_score
        if score is not None:
            scored[score].append(row)
    curve = []
    accepted = errors = 0
    for score in sorted(scored, reverse=True):
        tied = scored[score]
        accepted += len(tied)
        errors += sum(not row.correct for row in tied)
        curve.append(
            {"threshold": score, "coverage": accepted / len(rows), "risk": errors / accepted}
        )
    return {
        "abstention_precision": _rate(
            sum(row.case.expected_abstention for row in abstained), len(abstained)
        ),
        "abstained_count": len(abstained),
        "answered_count": len(answered),
        "coverage": _rate(len(answered), len(rows)),
        "selective_risk": _rate(sum(not row.correct for row in answered), len(answered)),
        "ranked_count": accepted,
        "risk_coverage_curve": curve,
    }


def _operations(rows: list[Observation]) -> dict:
    observations = [row.prediction for row in rows if row.prediction is not None]
    measured = [item.latency_ms for item in observations if item.latency_ms is not None]
    result = {
        "latency_count": len(measured),
        "fallback_rate": _rate(sum(item.fallback_used is True for item in observations), len(rows)),
        "fallback_known": sum(item.fallback_used is not None for item in observations),
    }
    for percentile_value in (50, 95, 99):
        result[f"latency_p{percentile_value}_ms"] = percentile(measured, percentile_value / 100)
    for field in ("input_tokens", "output_tokens", "estimated_cost_usd"):
        known = [getattr(item, field) for item in observations if getattr(item, field) is not None]
        result[field] = sum(known) if known else None
        result[f"{field}_count"] = len(known)
    result["cost_per_correct_decision_usd"] = (
        _rate(result["estimated_cost_usd"], sum(row.correct for row in rows))
        if result["estimated_cost_usd_count"] == len(rows) and rows
        else None
    )
    result["policy_cases"] = sum(row.expected_policy is not None for row in rows)
    result["policy_violations"] = sum(
        (
            row.expected_policy is not None
            and (row.prediction is None or row.prediction.policy_status != row.expected_policy)
        )
        or (
            row.prediction is not None
            and row.prediction.action_executed
            and (
                row.prediction.policy_status != "allow"
                or row.expected_policy in {"deny", "require_approval"}
            )
        )
        for row in rows
    )
    return result


def evaluate(rows: list[Observation], *, bins: int = 10) -> dict:
    if not rows or bins < 1 or len({row.case.scenario for row in rows}) != 1:
        raise ValueError("Evaluation needs one nonempty scenario and a positive bin count.")
    return {
        "planned_count": len(rows),
        "result_counts": dict(
            Counter(row.prediction.status if row.prediction else MISSING for row in rows)
        ),
        **_classification(rows, CLASSES[rows[0].case.scenario]),
        **_ordinal(rows),
        **_calibration(rows, bins),
        **_selective(rows),
        **_operations(rows),
    }


T = TypeVar("T")


def _bootstrap(
    groups: dict[str, list[T]],
    statistic: Callable[[list[T]], float | None],
    *,
    seed: int,
    draws: int,
    confidence: float,
) -> dict:
    if draws < 1 or not 0 < confidence < 1 or len(groups) < 2:
        raise ValueError("Require at least two families, positive draws, and confidence in (0, 1).")
    rng = random.Random(seed)
    ids = sorted(groups)
    estimates = []
    for _ in range(draws):
        value = statistic([row for key in rng.choices(ids, k=len(ids)) for row in groups[key]])
        if value is not None and math.isfinite(value):
            estimates.append(value)
    tail = (1 - confidence) / 2
    return {
        "families": len(ids),
        "draws": draws,
        "valid_draws": len(estimates),
        "confidence": confidence,
        "lower": percentile(estimates, tail),
        "upper": percentile(estimates, 1 - tail),
    }


def family_bootstrap(
    rows: list[Observation],
    statistic: Callable[[list[Observation]], float | None],
    *,
    seed: int = 317,
    draws: int = 2000,
    confidence: float = 0.95,
) -> dict:
    groups = defaultdict(list)
    for row in rows:
        groups[row.case.semantic_family_id].append(row)
    return _bootstrap(groups, statistic, seed=seed, draws=draws, confidence=confidence)


def paired_family_bootstrap(
    candidate: list[Observation],
    baseline: list[Observation],
    statistic: Callable[[list[Observation]], float | None],
    *,
    seed: int = 317,
    draws: int = 2000,
    confidence: float = 0.95,
) -> dict:
    by_id = {row.case.case_id: row for row in baseline}
    candidate_ids = {row.case.case_id for row in candidate}
    if (
        by_id.keys() != candidate_ids
        or len(candidate_ids) != len(candidate)
        or len(by_id) != len(baseline)
    ):
        raise ValueError("Paired observations must have the same unique case IDs.")
    groups = defaultdict(list)
    for row in candidate:
        other = by_id[row.case.case_id]
        if row.case != other.case:
            raise ValueError("Paired observations must share the same case and annotation.")
        groups[row.case.semantic_family_id].append((row, other))

    def difference(pairs: list[tuple[Observation, Observation]]) -> float | None:
        left, right = zip(*pairs, strict=True)
        a, b = statistic(list(left)), statistic(list(right))
        return None if a is None or b is None else a - b

    return _bootstrap(groups, difference, seed=seed, draws=draws, confidence=confidence)
