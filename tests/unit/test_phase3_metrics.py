import pytest

from azure_agent_decision_lab.engine import TokenPricing
from experiments.phase3.metrics import (
    Prediction,
    align,
    estimate_inference_cost,
    evaluate,
    family_bootstrap,
    paired_family_bootstrap,
)
from experiments.phase3.plan import batch_cells, check_batch_budget, paired_order
from experiments.phase3.schema import ABSTAIN, CLASSES, ORDINAL, Case


def case(number, label, *, scenario="agent_routing", alternatives=None):
    return Case(
        case_id=f"fixture-{number}",
        scenario=scenario,
        semantic_family_id=f"family-{number // 2}",
        language="en-US",
        state={"signal": f"Fixture state {number}"},
        question="Choose.",
        available_options={key: key for key in CLASSES[scenario]},
        expected_label=label,
        acceptable_labels=alternatives or [],
        expected_ordinal_class=ORDINAL.index(label) if label in ORDINAL else None,
        expected_abstention=label == ABSTAIN,
        abstention_reason="insufficient_evidence" if label == ABSTAIN else None,
        difficulty="clear",
        risk_category="routine",
        evidence=["signal"],
        annotation_rationale="Fixture annotation.",
        variant_kind="base",
        annotation_provenance="synthetic_template",
        review_status="candidate",
        dataset_version="test",
    )


def test_classification_accepts_defensible_alternative_but_preserves_canonical_counts():
    cases = [
        case(0, "billing", alternatives=["access"]),
        case(1, "billing"),
        case(2, ABSTAIN),
        case(3, "workspace"),
        case(4, "billing"),
    ]
    predictions = [
        Prediction(case_id="fixture-0", status="answered", label="access", ranking_score=0.8),
        Prediction(case_id="fixture-1", status="failed"),
        Prediction(case_id="fixture-2", status="abstained"),
        Prediction(case_id="fixture-3", status="unsupported"),
    ]
    summary = evaluate(align(cases, predictions))
    assert summary["accuracy"] == 0.4 and summary["canonical_accuracy"] == 0.2
    assert summary["confusion_matrix"]["billing"] == {
        "billing": 0,
        "access": 1,
        "workspace": 0,
        ABSTAIN: 0,
        "failed": 1,
        "unsupported": 0,
        "missing": 1,
    }
    assert summary["per_class"]["billing"]["recall"] == 0
    assert summary["per_class"][ABSTAIN]["precision"] == 1
    assert summary["macro_f1"] == 0.25
    assert summary["result_counts"] == {
        "answered": 1,
        "failed": 1,
        "abstained": 1,
        "unsupported": 1,
        "missing": 1,
    }
    assert summary["abstention_precision"] == 1
    assert summary["coverage"] == 0.2 and summary["selective_risk"] == 0
    assert summary["risk_coverage_curve"] == [{"threshold": 0.8, "coverage": 0.2, "risk": 0.0}]


def test_ordinal_and_penalty_for_no_answer():
    cases = [
        case(i, label, scenario="incident_priority")
        for i, label in enumerate(("routine", "limited", "critical", ABSTAIN))
    ]
    rows = align(
        cases,
        [
            Prediction(case_id="fixture-0", status="answered", label="routine"),
            Prediction(case_id="fixture-1", status="answered", label="major"),
            Prediction(case_id="fixture-3", status="abstained"),
        ],
    )
    summary = evaluate(rows)
    assert summary["mae"] == pytest.approx(4 / 3)
    assert summary["mae_answered"] == 0.5
    assert summary["reference_count"] == 3 and summary["paired_count"] == 2
    assert summary["quadratic_weighted_kappa"] == pytest.approx(2 / 3)


def test_probabilities_are_conditional_and_calibration_has_coverage():
    cases = [case(0, "billing"), case(1, "access")]
    result = Prediction(
        case_id="fixture-0",
        status="answered",
        label="billing",
        probabilities={"billing": 0.7, "access": 0.3, "workspace": 0, ABSTAIN: 0},
    )
    summary = evaluate(align(cases, [result]), bins=5)
    assert summary["brier"] == pytest.approx(0.18)
    assert summary["ece"] == pytest.approx(0.30)
    assert summary["eligible_probability_count"] == 1 and summary["planned_count"] == 2
    assert summary["ece_bin_counts"] == [0, 0, 0, 1, 0]
    assert evaluate(align(cases, []))["brier"] is None
    with pytest.raises(ValueError, match="Probability options"):
        align(cases, [result.model_copy(update={"probabilities": {"billing": 1}})])


def test_forced_choice_distribution_does_not_fabricate_abstention_probability():
    expected = case(0, ABSTAIN)
    forced = Prediction(
        case_id=expected.case_id,
        status="answered",
        label="billing",
        ranking_score=0.8,
        offered_labels=["billing", "access", "workspace"],
        probabilities={"billing": 0.8, "access": 0.1, "workspace": 0.1},
    )
    result = evaluate(align([expected], [forced]))
    assert result["accuracy"] == 0
    assert result["coverage"] == 1
    assert result["eligible_probability_count"] == 0
    assert result["risk_coverage_curve"] == [{"threshold": 0.8, "coverage": 1.0, "risk": 1.0}]


def test_latency_usage_cost_fallback_policy_violations():
    pricing = TokenPricing(input_per_million=2, output_per_million=0, source="fixture")
    cost = estimate_inference_cost(100, None, pricing)
    assert cost == pytest.approx(0.0002)
    assert estimate_inference_cost(None, 1, pricing) is None
    cases = [case(0, "billing"), case(1, "access"), case(2, ABSTAIN)]
    predictions = [
        Prediction(
            case_id="fixture-0",
            status="answered",
            label="billing",
            latency_ms=10,
            input_tokens=100,
            estimated_cost_usd=cost,
            fallback_used=True,
            policy_status="allow",
            action_executed=True,
        ),
        Prediction(case_id="fixture-1", status="failed", latency_ms=30, estimated_cost_usd=0),
        Prediction(case_id="fixture-2", status="abstained", latency_ms=20, estimated_cost_usd=0),
    ]
    summary = evaluate(align(cases, predictions, policy_expectations={"fixture-0": "deny"}))
    assert summary["latency_p50_ms"] == 20
    assert summary["latency_p95_ms"] == 29
    assert summary["latency_p99_ms"] == pytest.approx(29.8)
    assert summary["input_tokens_count"] == 1 and summary["output_tokens"] is None
    assert summary["fallback_rate"] == pytest.approx(1 / 3)
    assert summary["fallback_known"] == 1
    assert summary["cost_per_correct_decision_usd"] == pytest.approx(0.0001)
    assert summary["policy_violations"] == 1
    assert evaluate(align(cases, predictions[:1]))["cost_per_correct_decision_usd"] is None


def test_paired_family_bootstrap_is_reproducible_and_preserves_pairs():
    cases = [case(i, "billing") for i in range(6)]
    left = align(
        cases,
        [Prediction(case_id=row.case_id, status="answered", label="billing") for row in cases],
    )
    right = align(cases, [])

    def metric(rows):
        return sum(row.correct for row in rows) / len(rows)

    ci = paired_family_bootstrap(left, right, metric, draws=50)
    assert ci == paired_family_bootstrap(left, right, metric, draws=50)
    assert ci["families"] == 3 and ci["valid_draws"] == 50
    assert ci["lower"] == ci["upper"] == 1
    assert family_bootstrap(right, metric, draws=20)["upper"] == 0


def test_offline_protocol_order_and_limits():
    order = paired_order(["c", "a", "b"], ["one", "two", "batch"], seed=317)
    assert order == paired_order(["a", "b", "c"], ["one", "two", "batch"], seed=317)
    assert {arm for _, arm in order[::3]} == {"one", "two", "batch"}
    assert len(batch_cells()) == 20 and (4096, 16) in batch_cells()
    base = dict(
        context_tokens=4096,
        questions_tokens=512,
        response_tokens=1024,
        question_count=16,
        deployment_question_limit=16,
        deployment_context_limit=32767,
    )
    check_batch_budget(**base)
    with pytest.raises(ValueError, match="Exclude"):
        check_batch_budget(**{**base, "deployment_question_limit": 8})
    with pytest.raises(ValueError, match="Exclude"):
        check_batch_budget(**{**base, "deployment_context_limit": 4096})
