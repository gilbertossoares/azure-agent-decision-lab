import pytest

from experiments.phase1b.analysis.metrics import (
    agreement,
    decision_label,
    estimate_cost,
    latency_summary,
    probability_variance,
    summarize,
    usage_summary,
)
from experiments.phase1b.plan import EXPERIMENTS


def test_agreement_flip_rate_and_probability_variance():
    a, b, c = (
        {
            "question_type": "choice",
            "prediction": prediction,
            "probability_distribution": {"a": p, "b": 1 - p},
        }
        for prediction, p in [("a", 0.75), ("a", 0.50), ("b", 0.25)]
    )
    assert agreement([(a, b), (a, c), (b, c)]) == {
        "compared_pairs": 3,
        "agreement_rate": 1 / 3,
        "prediction_flip_rate": 2 / 3,
    }
    assert probability_variance([a, b, c])["a"]["variance"] == pytest.approx(1 / 24)
    assert probability_variance([a])["a"]["variance"] is None
    assert agreement([])["agreement_rate"] is None


def test_numeric_decisions_and_latency():
    assert decision_label({"question_type": "noul", "prediction": 0.5}) is True
    assert decision_label({"question_type": "score", "prediction": 1.5}) == 2
    assert latency_summary([30, 10, 20]) == {
        "observations": 3,
        "p50_ms": 20,
        "p95_ms": 29,
    }
    assert latency_summary([])["p50_ms"] is None


def test_cost_is_partial_when_billable_usage_is_missing():
    pricing = {"input_per_million": 0.042, "output_per_million": 0}
    row = {"input_tokens": 100, "output_tokens": None}
    assert estimate_cost(row, pricing) == pytest.approx(0.0000042)
    assert estimate_cost({}, pricing) is None
    assert estimate_cost(row, None) is None
    result = usage_summary([row, {}], pricing)
    assert result["output_tokens"] is None
    assert result["input_tokens"] == 100
    assert result["priced_attempts"] == 1
    assert not result["estimate_covers_all_attempts"]


def test_abstention_threshold_uses_selected_label_probability():
    rows = [
        {
            "event": "request",
            "job_id": variant,
            "experiment_id": "EXP-005",
            "attempt_count": 1,
            "status": "ok",
            "case_id": "ambiguous",
            "stratum": "ambiguous",
            "variant": variant,
            "latency_ms": 10,
            "answers": {
                "route": {
                    "question_type": "choice",
                    "prediction": selected,
                    "probability_distribution": {selected: 0.60, "account": 0.40},
                }
            },
        }
        for variant, selected in [("forced", "billing"), ("explicit", "cannot_determine")]
    ]
    summary = summarize(
        {
            "run_id": "mock",
            "profile": {"abstention_threshold": 0.7},
            "plan": {
                "planned_requests": 2,
                "experiment_requests": {exp: 2 if exp == "EXP-005" else 0 for exp in EXPERIMENTS},
            },
        },
        rows,
    )["experiments"]["EXP-005"]
    assert summary["by_strategy"]["forced"]["abstention_rate"] == 0
    assert summary["by_strategy"]["explicit"]["abstention_rate"] == 1
    assert summary["by_stratum"]["ambiguous"]["external_threshold"]["abstention_rate"] == 1
