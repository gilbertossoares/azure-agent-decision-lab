import base64
import json
import logging
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from azure.core.exceptions import ClientAuthenticationError
from pydantic import SecretStr

from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.errors import (
    DecisionAuthError,
    DecisionHTTPError,
    DecisionResponseError,
    DecisionTimeoutError,
    DecisionTransportError,
)
from azure_agent_decision_lab.examples import example_request
from azure_agent_decision_lab.models import (
    ChoiceAnswer,
    DecisionRequest,
    NoulAnswer,
    NoulQuestion,
    ScoreAnswer,
)
from azure_agent_decision_lab.providers import microsoft

_KEY = "private-test-api-key"
_SENSITIVE = "private-test-content"
_RESPONSE_MODEL = "microsoft-decision-1.1"


@pytest.fixture
def settings():
    return AzureDecisionSettings(
        endpoint="https://foundry.example.test",
        deployment="test-deployment",
        auth_mode="api_key",
        api_key=SecretStr(_KEY),
        timeout_seconds=3.5,
    )


@pytest.fixture
def noul_request():
    return DecisionRequest(
        state=_SENSITIVE, questions={"noul": NoulQuestion(instructions="Is it?")}
    )


def test_batch_payload_and_result(settings, caplog):
    example = example_request("batch")
    example.state["note"] = None
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "model": _RESPONSE_MODEL,
                "answers": {
                    "noul": {"type": "noul", "noul": 0.75},
                    "choice": {
                        "type": "choice",
                        "choice": "engineering",
                        "probabilities": {"billing": 0.0, "engineering": 0.75, "support": 0.25},
                        "confidence": 0.5,
                    },
                    "score": {
                        "type": "score",
                        "score": 2.5,
                        "probabilities": {"0": 0.0, "1": 0.0, "2": 0.5, "3": 0.5},
                    },
                },
                "usage": {"input_tokens": 123, "output_tokens": 0},
            },
        )

    with (
        caplog.at_level(logging.INFO, logger=microsoft.__name__),
        microsoft.MicrosoftDecisionProvider(
            settings, transport=httpx.MockTransport(respond)
        ) as provider,
    ):
        result = provider.decide(example)

    (sent,) = calls
    assert sent.method == "POST"
    assert str(sent.url) == "https://foundry.example.test/providers/microsoft/v1/systemone"
    assert sent.headers["api-key"] == _KEY
    assert "authorization" not in sent.headers
    assert sent.extensions["timeout"] == dict.fromkeys(("connect", "read", "write", "pool"), 3.5)
    assert json.loads(sent.content) == {
        "model": settings.deployment,
        "state": example.state,
        "questions": {
            name: question.model_dump(exclude_none=True)
            for name, question in example.questions.items()
        },
    }
    assert isinstance(result.answers["noul"], NoulAnswer)
    assert result.answers["noul"].noul == 0.75
    assert isinstance(result.answers["choice"], ChoiceAnswer)
    assert result.answers["choice"].choice == "engineering"
    assert isinstance(result.answers["score"], ScoreAnswer)
    assert result.answers["score"].score == 2.5
    assert result.model == _RESPONSE_MODEL
    assert result.deployment == settings.deployment
    assert result.usage.input_tokens == 123
    assert result.usage.output_tokens == 0
    assert result.latency_ms >= 0
    assert "deployment='test-deployment'" in caplog.text
    assert "input_tokens=123 output_tokens=0" in caplog.text
    assert _KEY not in caplog.text
    assert example.state["message"] not in caplog.text


def test_image_asset_wire_format(settings):
    path = Path(__file__).parents[2] / "examples" / "red-square.png"
    example = example_request("image", path)

    def respond(request):
        body = json.loads(request.content)
        assert body["state"] == "Inspect the supplied image: image:sample.png"
        asset = body["assets"]["sample.png"]
        assert asset.keys() == {"type", "format", "data_base64"}
        assert asset["type"] == "image"
        assert asset["format"] == "png"
        assert base64.b64decode(asset["data_base64"]) == path.read_bytes()
        assert "criteria" not in body["questions"]["red_shape"]
        return httpx.Response(
            200,
            json={"model": _RESPONSE_MODEL, "answers": {"red_shape": {"type": "noul", "noul": 1}}},
        )

    with microsoft.MicrosoftDecisionProvider(
        settings, transport=httpx.MockTransport(respond)
    ) as provider:
        assert provider.decide(example).usage is None


def test_entra_reuses_client_and_token_provider(settings, noul_request, monkeypatch):
    credential = Mock()
    default_credential = Mock(return_value=credential)
    get_token = Mock(side_effect=["first-token", "second-token"])
    build_token_provider = Mock(return_value=get_token)
    monkeypatch.setattr(microsoft, "DefaultAzureCredential", default_credential)
    monkeypatch.setattr(microsoft, "get_bearer_token_provider", build_token_provider)
    entra = AzureDecisionSettings(
        endpoint=settings.endpoint,
        deployment=settings.deployment,
        auth_mode="entra",
        api_key=SecretStr(_KEY),
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={"model": _RESPONSE_MODEL, "answers": {"noul": {"type": "noul", "noul": 0}}},
        )

    transport = httpx.MockTransport(respond)
    close = Mock(wraps=transport.close)
    monkeypatch.setattr(transport, "close", close)
    with microsoft.MicrosoftDecisionProvider(entra, transport=transport) as provider:
        provider.decide(noul_request)
        provider.decide(noul_request)

    assert [request.headers["authorization"] for request in requests] == [
        "Bearer first-token",
        "Bearer second-token",
    ]
    assert all("api-key" not in request.headers for request in requests)
    default_credential.assert_called_once_with()
    build_token_provider.assert_called_once_with(
        credential, "https://cognitiveservices.azure.com/.default"
    )
    credential.close.assert_called_once()
    close.assert_called_once()


def test_credential_failure_stops_before_inference(settings, noul_request, monkeypatch, caplog):
    monkeypatch.setattr(microsoft, "DefaultAzureCredential", Mock())
    monkeypatch.setattr(
        microsoft,
        "get_bearer_token_provider",
        Mock(return_value=Mock(side_effect=ClientAuthenticationError(message=_SENSITIVE))),
    )
    entra = AzureDecisionSettings(
        endpoint=settings.endpoint, deployment=settings.deployment, auth_mode="entra"
    )
    respond = Mock()
    with (
        caplog.at_level(logging.INFO, logger=microsoft.__name__),
        microsoft.MicrosoftDecisionProvider(
            entra, transport=httpx.MockTransport(respond)
        ) as provider,
        pytest.raises(DecisionAuthError) as error,
    ):
        provider.decide(noul_request)
    respond.assert_not_called()
    assert _SENSITIVE not in str(error.value)
    assert _SENSITIVE not in caplog.text


@pytest.mark.parametrize("status", [302, 400, 401, 403, 404, 422, 429, 500])
def test_http_errors_do_not_expose_body_or_follow_redirects(status, settings, noul_request, caplog):
    respond = Mock(
        return_value=httpx.Response(
            status, text=_SENSITIVE, headers={"Location": "https://other.example.test"}
        )
    )
    with (
        caplog.at_level(logging.INFO, logger=microsoft.__name__),
        microsoft.MicrosoftDecisionProvider(
            settings, transport=httpx.MockTransport(respond)
        ) as provider,
        pytest.raises(DecisionHTTPError) as error,
    ):
        provider.decide(noul_request)

    respond.assert_called_once()
    assert error.value.status_code == status
    assert "decision_failed" in caplog.text
    assert _SENSITIVE not in str(error.value)
    assert _SENSITIVE not in caplog.text
    assert _KEY not in caplog.text


@pytest.mark.parametrize(
    ("failure", "expected"),
    [(httpx.ReadTimeout, DecisionTimeoutError), (httpx.ConnectError, DecisionTransportError)],
)
def test_transport_errors(failure, expected, settings, noul_request):
    respond = Mock(side_effect=failure(_SENSITIVE))
    with (
        microsoft.MicrosoftDecisionProvider(
            settings, transport=httpx.MockTransport(respond)
        ) as provider,
        pytest.raises(expected) as error,
    ):
        provider.decide(noul_request)
    assert _SENSITIVE not in str(error.value)


@pytest.mark.parametrize(
    "answers",
    [
        {},
        {"unknown": {"type": "noul", "noul": 0.5}},
        {"noul": {"type": "score", "score": 0.5, "probabilities": {"0": 0.5, "1": 0.5}}},
        {"noul": {"type": "noul", "noul": 1.5}},
        {"noul": {"type": "noul", "noul": "0.5"}},
        {"noul": {"type": "noul", "noul": True}},
    ],
)
def test_rejects_mismatched_or_invalid_answers(answers, settings, noul_request):
    respond = Mock(
        return_value=httpx.Response(200, json={"model": _RESPONSE_MODEL, "answers": answers})
    )
    with (
        microsoft.MicrosoftDecisionProvider(
            settings, transport=httpx.MockTransport(respond)
        ) as provider,
        pytest.raises(DecisionResponseError),
    ):
        provider.decide(noul_request)


def test_invalid_json_is_sanitized(settings, noul_request):
    respond = Mock(return_value=httpx.Response(200, text=_SENSITIVE))
    with (
        microsoft.MicrosoftDecisionProvider(
            settings, transport=httpx.MockTransport(respond)
        ) as provider,
        pytest.raises(DecisionResponseError) as error,
    ):
        provider.decide(noul_request)
    assert _SENSITIVE not in str(error.value)


@pytest.mark.parametrize(
    ("kind", "answer", "message"),
    [
        (
            "choice",
            {"type": "choice", "choice": "engineering", "probabilities": {"engineering": 1}},
            "unexpected choice options",
        ),
        (
            "score",
            {"type": "score", "score": 4, "probabilities": {"0": 0, "1": 0, "2": 0, "3": 1}},
            "unexpected score levels",
        ),
    ],
)
def test_rejects_answers_outside_submitted_criteria(kind, answer, message, settings):
    respond = Mock(
        return_value=httpx.Response(200, json={"model": _RESPONSE_MODEL, "answers": {kind: answer}})
    )
    with (
        microsoft.MicrosoftDecisionProvider(
            settings, transport=httpx.MockTransport(respond)
        ) as provider,
        pytest.raises(DecisionResponseError, match=message),
    ):
        provider.decide(example_request(kind))
