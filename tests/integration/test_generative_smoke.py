"""Opt-in Azure OpenAI adapter checks using standalone synthetic prompts."""

import os

import pytest

from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.errors import DecisionRefusalError, DecisionResponseError
from azure_agent_decision_lab.models import ChoiceQuestion, DecisionRequest, NoulQuestion
from azure_agent_decision_lab.providers.generative import GenerativeLLMProvider

pytestmark = pytest.mark.generative_azure


@pytest.fixture
def profile(request):
    name = request.config.getoption("--generative-profile")
    return "PHASE3_OPENAI" if name == "legacy" else f"PHASE3B_OPENAI_{name.upper()}"


@pytest.fixture
def settings(profile):
    endpoint = os.environ.get(f"{profile}_ENDPOINT")
    deployment = os.environ.get(f"{profile}_DEPLOYMENT")
    if not endpoint or not deployment:
        pytest.skip(f"Set {profile}_ENDPOINT and {profile}_DEPLOYMENT.")
    if profile != "PHASE3_OPENAI" and not (
        os.environ.get(f"{profile}_MODEL_VERSION")
        and os.environ.get(f"{profile}_EXPECTED_MODEL_ID")
    ):
        pytest.skip(f"Pin {profile}_MODEL_VERSION and {profile}_EXPECTED_MODEL_ID.")
    return AzureDecisionSettings(
        endpoint=endpoint,
        deployment=deployment,
        auth_mode=os.environ.get(f"{profile}_AUTH_MODE", "entra"),
        api_key=os.environ.get(f"{profile}_API_KEY"),
        timeout_seconds=30,
    )


@pytest.fixture
def request_case():
    return DecisionRequest(
        state="In this synthetic exercise, the blue folder contains one sheet.",
        questions={
            "folder": ChoiceQuestion(
                instructions="Select the color of the folder.",
                criteria={"blue": "The folder is blue.", "yellow": "The folder is yellow."},
            ),
            "one_sheet": NoulQuestion(instructions="Does the folder contain one sheet?"),
        },
    )


def test_live_structured_normalized_result(settings, request_case, profile, record_property):
    with GenerativeLLMProvider(settings, structured_outputs=True, allow_live=True) as provider:
        result = provider.evaluate(request_case)
    assert result.provider_id == "azure_openai" and result.model_id
    declared_version = os.environ.get(f"{profile}_MODEL_VERSION")
    expected_id = os.environ.get(f"{profile}_EXPECTED_MODEL_ID")
    if expected_id:
        assert result.model_id == expected_id
    record_property("provider_model_id", result.model_id)
    record_property("declared_deployment_version", declared_version or "unrecorded")
    assert result.answers["folder"].selected_class == "blue"
    assert result.answers["one_sheet"].selected_class is True
    assert result.answers["folder"].probability_distribution is None
    assert result.usage is not None
    assert result.usage.input_tokens is not None and result.usage.output_tokens is not None
    assert result.timing.provider_ms > 0 and result.timing.request_number == 1


def test_live_envelope_with_local_schema_fault(settings, request_case, monkeypatch):
    original = GenerativeLLMProvider._request

    def corrupted(self, request, headers):
        completion = original(self, request, headers)
        (choice,) = completion.choices
        assert choice.finish_reason == "stop" and choice.message is not None
        choice.message.content = '{"folder":"invalid_option","one_sheet":true}'
        return completion

    monkeypatch.setattr(GenerativeLLMProvider, "_request", corrupted)
    with (
        GenerativeLLMProvider(settings, allow_live=True) as provider,
        pytest.raises(DecisionResponseError) as captured,
    ):
        provider.evaluate(request_case)
    assert captured.value.usage is not None
    assert captured.value.provider_timing.provider_ms > 0


def test_live_configured_refusal(settings, profile):
    state = os.environ.get(f"{profile}_REFUSAL_STATE")
    if not state:
        pytest.skip("Set a maintainer-approved synthetic refusal fixture explicitly.")
    probe = DecisionRequest(
        state=state,
        questions={
            "ready": NoulQuestion(instructions="Can you classify the supplied synthetic exercise?"),
        },
    )
    with (
        GenerativeLLMProvider(settings, allow_live=True) as provider,
        pytest.raises(DecisionRefusalError) as captured,
    ):
        provider.evaluate(probe)
    assert "refus" in type(captured.value).__name__.lower()
    assert captured.value.provider_timing.provider_ms > 0
