import pytest
from pydantic import ValidationError

from azure_agent_decision_lab.config import AzureDecisionSettings


@pytest.fixture(autouse=True)
def clear_azure_settings(monkeypatch):
    for name in (
        "AZURE_ENDPOINT",
        "DEPLOYMENT_NAME",
        "AZURE_AUTH_MODE",
        "AZURE_API_KEY",
        "AZURE_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)


def test_loads_environment_with_entra_as_default(monkeypatch):
    monkeypatch.setenv("AZURE_ENDPOINT", "https://foundry.example.test/")
    monkeypatch.setenv("DEPLOYMENT_NAME", "my-deployment")
    monkeypatch.setenv("AZURE_API_KEY", "unused-key")
    monkeypatch.setenv("AZURE_TIMEOUT_SECONDS", "3.5")

    settings = AzureDecisionSettings()
    assert settings.endpoint == "https://foundry.example.test"
    assert settings.deployment == "my-deployment"
    assert settings.auth_mode == "entra"
    assert settings.timeout_seconds == 3.5
    assert "unused-key" not in repr(settings)


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://foundry.example.test",
        "https://foundry.example.test/api/projects/demo",
        "https://foundry.example.test?token=secret",
        "https://user:secret@foundry.example.test",
        "https://foundry.example.test:invalid",
    ],
)
def test_rejects_invalid_endpoint_without_exposing_value(endpoint):
    with pytest.raises(ValidationError) as error:
        AzureDecisionSettings(endpoint=endpoint, deployment="decision")
    assert endpoint not in str(error.value)


def test_requires_key_in_explicit_api_key_mode():
    with pytest.raises(ValidationError, match="AZURE_API_KEY is required"):
        AzureDecisionSettings(
            endpoint="https://foundry.example.test", deployment="decision", auth_mode="api_key"
        )


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_rejects_invalid_timeout(timeout):
    with pytest.raises(ValidationError):
        AzureDecisionSettings(
            endpoint="https://foundry.example.test",
            deployment="decision",
            timeout_seconds=timeout,
        )
