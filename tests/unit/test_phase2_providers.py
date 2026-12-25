import json
from unittest.mock import Mock

import httpx
import pytest

from azure_agent_decision_lab import phase2
from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.engine import DecisionEngine, DecisionStrategy
from azure_agent_decision_lab.errors import (
    DecisionRefusalError,
    DecisionResponseError,
    UnsupportedDecisionError,
)
from azure_agent_decision_lab.models import (
    ChoiceQuestion,
    DecisionRequest,
    NoulQuestion,
    ScoreQuestion,
)
from azure_agent_decision_lab.providers import generative
from azure_agent_decision_lab.providers.classical import ClassicalMLProvider, TrainingSpec
from azure_agent_decision_lab.providers.generative import GenerativeLLMProvider
from azure_agent_decision_lab.providers.microsoft import MicrosoftDecisionProvider
from azure_agent_decision_lab.providers.rules import (
    ClassificationRule,
    DeterministicRuleProvider,
    RuleCondition,
    RuleSet,
)


@pytest.fixture
def settings():
    return AzureDecisionSettings(
        endpoint="https://fixture.example.test",
        deployment="fixture-deployment",
        auth_mode="api_key",
        api_key="fixture-key",
    )


@pytest.fixture
def mixed_request():
    return DecisionRequest(
        state="synthetic invoice id 1",
        questions={
            "route": ChoiceQuestion(
                instructions="Choose.", criteria={"billing": "Invoices", "help": "Support"}
            ),
            "ready": NoulQuestion(instructions="Ready?"),
        },
    )


def test_rules_record_all_matches_and_abstain_on_missing_field(mixed_request):
    rules = RuleSet(
        version="r1",
        rules=(
            ClassificationRule(
                id="first",
                question="route",
                selected_class="billing",
                conditions=(RuleCondition(path=("meta", "id"), operator="equals", value=1),),
            ),
            ClassificationRule(
                id="second",
                question="route",
                selected_class="help",
                conditions=(
                    RuleCondition(path=("message",), operator="contains", value="INVOICE"),
                ),
            ),
        ),
    )
    provider = DeterministicRuleProvider(rules)
    request = mixed_request.model_copy(update={"state": {"meta": {"id": 1}, "message": "invoice"}})
    result = provider.evaluate(request)
    assert result.model_id == "r1"
    assert result.answers["route"].matched_rule_ids == ("first", "second")
    assert result.answers["route"].selected_class == "billing"
    assert result.answers["route"].selected_probability is None
    assert result.answers["ready"].abstention_reason == "no_rule_match"
    outcome = DecisionEngine().decide(
        request, scenario="rule", strategy=DecisionStrategy.direct(provider)
    )
    assert outcome.questions["ready"].status == "abstained"
    assert outcome.status == "abstained"


def test_rule_first_skips_consultation_when_rule_matches_and_falls_back_when_missing(mixed_request):
    rules = DeterministicRuleProvider(
        RuleSet(
            version="r1",
            rules=(
                ClassificationRule(
                    id="first",
                    question="route",
                    selected_class="billing",
                    conditions=(RuleCondition(operator="contains", value="invoice"),),
                ),
            ),
        )
    )
    semantic = Mock()
    semantic.provider_id = "semantic"
    semantic.evaluate.side_effect = lambda request: (
        DeterministicRuleProvider(
            RuleSet(
                version="fallback",
                rules=(
                    ClassificationRule(
                        id="backup",
                        question="ready",
                        selected_class=True,
                        conditions=(RuleCondition(operator="contains", value="invoice"),),
                    ),
                ),
            )
        )
        .evaluate(request)
        .model_copy(update={"provider_id": "semantic"})
    )
    result = DecisionEngine().decide(
        mixed_request,
        scenario="routing",
        strategy=DecisionStrategy.rule_first(rules, semantic),
    )
    assert result.status == "accepted"
    assert list(semantic.evaluate.call_args.args[0].questions) == ["ready"]
    assert result.trace.stages[0].questions[1].reason == "no_rule_match"


def test_classical_binary_and_multiclass_persistence(tmp_path):
    roles = [
        ("duplicate invoice and payment", "billing"),
        ("incorrect charge on invoice", "billing"),
        ("password login reset", "help"),
        ("cannot log in to portal", "help"),
        ("application error crash", "technical"),
        ("application service unavailable", "technical"),
    ]
    readiness = [
        ("complete report identifier and evidence", True),
        ("complete evidence and error details", True),
        ("missing evidence, investigate later", False),
        ("missing data and unknown time", False),
    ]
    spec = TrainingSpec.model_validate(
        {
            "version": "fixture-v1",
            "tasks": {
                name: {
                    "question_type": kind,
                    "examples": [{"state": text, "label": label} for text, label in rows],
                }
                for name, kind, rows in (("route", "choice", roles), ("ready", "noul", readiness))
            },
        }
    )
    provider = ClassicalMLProvider.train(spec)
    artifact = tmp_path / "fixture.joblib"
    provider.save(artifact)
    with pytest.raises(ValueError, match="trusted"):
        ClassicalMLProvider.load(artifact)
    loaded = ClassicalMLProvider.load(artifact, trusted=True)
    request = DecisionRequest(
        state="duplicate invoice payment missing evidence",
        questions={
            "route": ChoiceQuestion(
                instructions="Choose.",
                criteria={
                    "billing": "Invoices",
                    "help": "Support",
                    "technical": "Software",
                },
            ),
            "ready": NoulQuestion(instructions="Ready?"),
        },
    )
    result = loaded.evaluate(request)
    assert provider.evaluate(request).answers == result.answers
    assert result.model_id == "fixture-v1"
    assert result.answers["route"].selected_class == "billing"
    assert sum(result.answers["route"].probability_distribution.values()) == pytest.approx(1)
    assert type(result.answers["ready"].selected_class) is bool
    assert result.answers["ready"].calibrated_probability is None
    with pytest.raises(UnsupportedDecisionError):
        loaded.evaluate(
            DecisionRequest(
                state="fixture",
                questions={
                    "rating": ScoreQuestion(instructions="Rate.", criteria=["low", "high"]),
                },
            )
        )


def test_generative_opt_in_guard_and_structured_outputs(monkeypatch, settings, mixed_request):
    credential = Mock(side_effect=AssertionError("Offline provider initialized a credential"))
    monkeypatch.setattr(generative, "DefaultAzureCredential", credential)
    with pytest.raises(ValueError, match="explicit live opt-in"):
        GenerativeLLMProvider(settings)

    def mock_chat(request):
        assert request.url.path == "/openai/v1/chat/completions"
        payload = json.loads(request.content)
        schema = payload["response_format"]["json_schema"]
        assert schema["strict"] and schema["schema"]["additionalProperties"] is False
        assert schema["schema"]["properties"] == {
            "route": {"type": "string", "enum": ["billing", "help"]},
            "ready": {"type": "boolean"},
        }
        assert payload["model"] == settings.deployment
        assert "tools" not in payload and "logprobs" not in payload
        return httpx.Response(
            200,
            json={
                "model": "chat-fixture",
                "usage": {"prompt_tokens": 12, "completion_tokens": 4},
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"route":"billing","ready":false}'},
                    }
                ],
            },
        )

    with GenerativeLLMProvider(settings, transport=httpx.MockTransport(mock_chat)) as provider:
        first = provider.evaluate(mixed_request)
        second = provider.evaluate(mixed_request)
    assert first.timing.request_number == 1 and second.timing.request_number == 2
    assert first.timing.initialization_ms >= 0 and first.timing.credential_acquisition_ms is None
    assert first.usage.input_tokens == 12 and first.usage.output_tokens == 4
    assert first.answers["ready"].selected_class is False
    assert first.answers["route"].selected_probability is None
    assert first.answers["route"].self_reported_confidence is None
    credential.assert_not_called()


@pytest.mark.parametrize(
    ("choice", "error"),
    [
        (
            {"finish_reason": "stop", "message": {"refusal": "private content"}},
            DecisionRefusalError,
        ),
        ({"finish_reason": "content_filter", "message": {}}, DecisionRefusalError),
        ({"finish_reason": "length", "message": {"content": "{}"}}, DecisionResponseError),
        (
            {
                "finish_reason": "stop",
                "message": {"content": '{"route":"billing","ready":"false"}'},
            },
            DecisionResponseError,
        ),
        (
            {
                "finish_reason": "stop",
                "message": {"content": '{"route":"billing","ready":false,"ready":true}'},
            },
            DecisionResponseError,
        ),
    ],
)
def test_generative_refusals_and_invalid_completions(choice, error, settings, mixed_request):
    def respond(request):
        assert json.loads(request.content)["response_format"]["type"] == "json_object"
        return httpx.Response(
            200,
            json={
                "model": "fixture",
                "choices": [choice],
                "usage": {"prompt_tokens": 12},
            },
        )

    with (
        GenerativeLLMProvider(
            settings,
            transport=httpx.MockTransport(respond),
            structured_outputs=False,
        ) as provider,
        pytest.raises(error) as caught,
    ):
        provider.evaluate(mixed_request)
    assert "private" not in str(caught.value)
    assert caught.value.usage.input_tokens == 12


def test_generative_prompt_filter_stops_cascade(settings, mixed_request):
    def respond(request):
        return httpx.Response(400, json={"error": {"code": "content_filter", "message": "secret"}})

    secondary = Mock()
    with GenerativeLLMProvider(settings, transport=httpx.MockTransport(respond)) as provider:
        result = DecisionEngine().decide(
            mixed_request,
            scenario="fixture",
            strategy=DecisionStrategy.cascade(provider, secondary),
        )
    secondary.evaluate.assert_not_called()
    assert result.status == "human_review_required"
    assert result.trace.stages[0].error_category == "refusal"
    assert "secret" not in result.trace.model_dump_json()


def test_microsoft_phase1_and_phase2_instrumentation(settings):
    request = phase2._request("batch")
    with MicrosoftDecisionProvider(
        settings, transport=httpx.MockTransport(phase2._system_one_fixture)
    ) as p:
        legacy_result = p.decide(request)
        result = p.evaluate(request)
    assert "timing" not in legacy_result.model_dump()
    assert result.timing.request_number == 2
    assert result.timing.initialization_ms >= 0
    assert result.model_id == result.legacy_result.model
    assert result.answers["impact"].continuous_score == 1.6


@pytest.mark.parametrize(
    ("example", "expected"),
    [
        ("rules", "accepted"),
        ("microsoft", "accepted"),
        ("classical", "accepted"),
        ("abstention", "abstained"),
        ("threshold", "accepted"),
        ("cascade", "accepted"),
        ("policy-denial", "accepted"),
        ("batch", "accepted"),
        ("generative", "accepted"),
    ],
)
def test_examples_default_to_simulated(example, expected, monkeypatch, capsys):
    def refuse_network(*args, **kwargs):
        raise AssertionError("A live HTTP transport was constructed.")

    monkeypatch.setattr(httpx.HTTPTransport, "__init__", refuse_network)
    assert phase2.main([example]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["mode"] == "simulated"
    assert output["decision"]["status"] == expected
    if example == "policy-denial":
        assert output["decision"]["trace"]["policy_status"] == "deny"
        assert output["simulated_tool"] is None
