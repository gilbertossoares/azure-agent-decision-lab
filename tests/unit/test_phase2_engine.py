from unittest.mock import Mock
from uuid import UUID

import pytest

from azure_agent_decision_lab.authorization import ActionProposal, ActionRule, PolicyEngine
from azure_agent_decision_lab.engine import (
    DecisionEngine,
    DecisionPolicy,
    DecisionStrategy,
    Threshold,
    TokenPricing,
    TraceOptions,
)
from azure_agent_decision_lab.errors import DecisionTimeoutError
from azure_agent_decision_lab.evidence import DecisionEvidence, ProviderResult, ProviderTiming
from azure_agent_decision_lab.models import (
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionRequest,
    DecisionResult,
    NoulAnswer,
    NoulQuestion,
    ScoreAnswer,
    ScoreQuestion,
    TokenUsage,
)
from azure_agent_decision_lab.provider import DecisionProvider
from azure_agent_decision_lab.workflow import DecisionWorkflow


class LegacyProvider(DecisionProvider):
    def __init__(self, answer):
        self.answer = answer

    def decide(self, request):
        return DecisionResult(
            answers={name: self.answer for name in request.questions},
            deployment="private-deployment",
            model="native-model",
            latency_ms=12,
        )


def source(provider_id, answers=None, *, error=None):
    provider = Mock()
    provider.provider_id = provider_id

    def evaluate(request):
        if error is not None:
            raise error
        return ProviderResult(
            provider_id=provider_id,
            model_id="fixture-model",
            deployment="private-deployment",
            answers={name: answers[name] for name in request.questions},
            timing=ProviderTiming(provider_ms=7),
            usage=TokenUsage(input_tokens=10, output_tokens=2),
        )

    provider.evaluate.side_effect = evaluate
    return provider


def route(*labels):
    return ChoiceQuestion(
        instructions="Classify the input.", criteria={label: label for label in labels}
    )


def criteria(metric, minimum, question_type="choice", **kwargs):
    return DecisionPolicy(
        thresholds={"scenario": {question_type: Threshold(metric=metric, minimum=minimum)}},
        **kwargs,
    )


def test_legacy_contract_and_distinct_metrics():
    request = DecisionRequest(state="fixture", questions={"route": route("a", "b")})
    provider = LegacyProvider(
        ChoiceAnswer(
            type="choice",
            choice="a",
            probabilities={"a": 0.85, "b": 0.15},
            confidence=0.32,
        )
    )
    wrapped = provider.evaluate(request)
    assert wrapped.legacy_result == provider.decide(request)
    assert set(wrapped.legacy_result.model_dump()) == {
        "answers",
        "model",
        "deployment",
        "usage",
        "latency_ms",
    }
    evidence = wrapped.answers["route"]
    assert evidence.selected_probability == 0.85
    assert evidence.provider_confidence == 0.32
    assert evidence.calibrated_probability is None
    assert wrapped.provider_id == "system_one" and wrapped.model_id == "native-model"

    engine = DecisionEngine()
    strategy = DecisionStrategy.confidence_based(provider)
    selected = engine.decide(
        request,
        scenario="scenario",
        strategy=strategy,
        policy=criteria("selected_probability", 0.85),
    )
    confidence = engine.decide(
        request,
        scenario="scenario",
        strategy=strategy,
        policy=criteria("provider_confidence", 0.85),
    )
    assert selected.status == "accepted"
    assert confidence.status == "fallback_required"


@pytest.mark.parametrize(
    ("p", "cutoff", "minimum", "label", "expected"),
    [
        (0.05, 0.5, 0.9, False, "accepted"),
        (0.50, 0.5, 0.5, True, "accepted"),
        (0.49, 0.5, 0.52, False, "fallback_required"),
        (0.60, 0.7, 0.50, False, "fallback_required"),
    ],
)
def test_binary_selected_probability_and_boundaries(p, cutoff, minimum, label, expected):
    provider = LegacyProvider(NoulAnswer(type="noul", noul=p))
    result = DecisionEngine().decide(
        DecisionRequest(state="fixture", questions={"gate": NoulQuestion(instructions="Ready?")}),
        scenario="scenario",
        strategy=DecisionStrategy.confidence_based(provider),
        policy=criteria("selected_probability", minimum, "noul", binary_cutoff=cutoff),
    )
    evidence = result.questions["gate"].evidence
    assert result.status == expected
    assert evidence.selected_class is label
    assert evidence.proposition_probability == p
    assert evidence.selected_probability == (p if label else 1 - p)


def test_proposition_cutoff_is_separate_from_selected_probability():
    provider = LegacyProvider(NoulAnswer(type="noul", noul=0.05))
    result = DecisionEngine().decide(
        DecisionRequest(state="fixture", questions={"gate": NoulQuestion(instructions="Ready?")}),
        scenario="scenario",
        strategy=DecisionStrategy.confidence_based(provider),
        policy=criteria(
            "proposition_probability", 0.8, "noul", below_threshold="human_review_required"
        ),
    )
    assert result.status == "human_review_required"


@pytest.mark.parametrize(
    ("distribution", "mode"),
    [
        ({"0": 0.4, "1": 0.25, "2": 0.35}, 0),
        ({"0": 0.4, "1": 0.2, "2": 0.4}, None),
    ],
)
def test_preserves_continuous_score_and_distinct_ordinal_mode(distribution, mode):
    score = sum(int(key) * value for key, value in distribution.items())
    provider = LegacyProvider(ScoreAnswer(type="score", score=score, probabilities=distribution))
    result = DecisionEngine().decide(
        DecisionRequest(
            state="fixture",
            questions={
                "rating": ScoreQuestion(
                    instructions="Rate it.", criteria=["low", "medium", "high"]
                ),
            },
        ),
        scenario="scenario",
        strategy=DecisionStrategy.direct(provider),
    )
    answer = result.questions["rating"].evidence
    assert answer.continuous_score == score
    assert answer.probability_distribution == distribution
    assert answer.most_probable_ordinal_class == mode
    assert answer.selected_class is None and answer.selected_probability is None


def test_explicit_abstention_precedes_threshold_and_halts_default_cascade():
    primary = LegacyProvider(
        ChoiceAnswer(
            type="choice",
            choice="hold",
            probabilities={"normal": 0.01, "hold": 0.99},
        )
    )
    fallback = source("second")
    result = DecisionEngine().decide(
        DecisionRequest(state="fixture", questions={"route": route("normal", "hold")}),
        scenario="scenario",
        strategy=DecisionStrategy.cascade(primary, fallback),
        policy=criteria("selected_probability", 0.80, abstention_labels={"hold"}),
    )
    assert result.status == "abstained"
    assert result.questions["route"].evidence.explicit_abstention is True
    assert result.trace.stages[0].questions[0].reason == "explicit_abstention"
    fallback.evaluate.assert_not_called()


def test_missing_probability_routes_only_unresolved_questions_and_tracks_cost():
    request = DecisionRequest(
        state={"message": "fixture"},
        questions={
            "route": route("a", "b"),
            "gate": NoulQuestion(instructions="Ready?"),
        },
    )
    primary = source(
        "primary",
        {
            "route": DecisionEvidence(question_type="choice", selected_class="a"),
            "gate": DecisionEvidence(question_type="noul", selected_class=True),
        },
    )
    second = source(
        "second",
        {
            "route": DecisionEvidence(
                question_type="choice",
                selected_class="b",
                selected_probability=0.8,
            )
        },
    )
    price = TokenPricing(input_per_million=2, output_per_million=1, source="unit test fixture")
    result = DecisionEngine(pricing={("second", "fixture-model"): price}).decide(
        request,
        scenario="scenario",
        strategy=DecisionStrategy.cascade(primary, second),
        policy=criteria("selected_probability", 0.8),
    )
    assert result.status == "accepted"
    assert result.questions["gate"].provider_id == "primary"
    assert result.questions["route"].provider_id == "second"
    forwarded = second.evaluate.call_args.args[0]
    assert list(forwarded.questions) == ["route"] and forwarded.state == request.state
    assert result.trace.stages[0].questions[0].reason == "threshold_metric_missing"
    assert result.trace.stages[0].questions[0].fallback_to_stage == 2
    assert result.trace.stages[1].estimated_cost_usd == pytest.approx(22 / 1_000_000)
    assert result.trace.stages[0].estimated_cost_usd is None
    assert result.trace.stages[1].usage.output_tokens == 2
    assert UUID(result.trace.correlation_id).version == 4


def test_provider_failure_fallback_and_depth_limit():
    request = DecisionRequest(state="private prompt", questions={"route": route("a", "b")})
    bad = source("bad", error=DecisionTimeoutError("private failure payload"))
    good = source("good", {"route": DecisionEvidence(question_type="choice", selected_class="a")})
    engine = DecisionEngine()
    stopped = engine.decide(
        request,
        scenario="scenario",
        strategy=DecisionStrategy.cascade(bad, good, max_depth=1),
    )
    assert stopped.status == "failed"
    assert stopped.trace.stages[0].questions[0].fallback_to_stage is None
    assert "private" not in stopped.trace.model_dump_json()
    good.evaluate.assert_not_called()
    recovered = engine.decide(
        request, scenario="scenario", strategy=DecisionStrategy.cascade(bad, good)
    )
    assert recovered.status == "accepted"
    assert recovered.trace.stages[0].error_category == "timeout"
    assert recovered.trace.stages[0].questions[0].fallback_to_stage == 2


def test_trace_redacts_prompt_question_names_labels_resources_and_action_parameters():
    secret = "field-that-must-not-appear"
    provider = source(
        "fixed",
        {
            secret: DecisionEvidence(
                question_type="choice",
                selected_class=secret,
                selected_probability=0.9,
                probability_distribution={secret: 0.9, "safe": 0.1},
            )
        },
    )
    request = DecisionRequest(state="secret-state", questions={secret: route(secret, "safe")})
    workflow = DecisionWorkflow(
        DecisionEngine(trace_options=TraceOptions(include_evidence=True, allowed_labels={"safe"})),
        PolicyEngine({}),
    )
    result = workflow.run(
        request,
        scenario=secret,
        strategy=DecisionStrategy.direct(provider),
        action=ActionProposal(action=secret, parameters={"payload": "secret-parameter"}),
    )
    trace = result.trace.model_dump_json()
    for value in (secret, "secret-state", "secret-parameter", "private-deployment"):
        assert value not in trace
    assert result.trace.stages[0].questions[0].raw_evidence["probability_distribution"] == {
        "safe": 0.1
    }
    assert result.status == "accepted"
    assert result.trace.policy_status == "deny"
    assert result.trace.workflow_ms >= result.trace.engine_ms


def test_policy_allowlist_required_fields_and_verified_approval():
    policy = PolicyEngine({"preview": ActionRule(required_parameters={"id"}, privileged=True)})
    assert (
        policy.authorize(ActionProposal(action="export"), verified_approval=True).status == "deny"
    )
    missing = ActionProposal(action="preview", parameters={"id": " ", "approved": True})
    assert policy.authorize(missing, verified_approval=True).reason == "required_parameter_missing"
    proposal = ActionProposal(action="preview", parameters={"id": 0, "approved": True})
    assert policy.authorize(proposal).status == "require_approval"
    assert policy.authorize(proposal, verified_approval=True).status == "allow"
