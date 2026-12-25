import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.examples import example_request
from azure_agent_decision_lab.providers.microsoft import MicrosoftDecisionProvider

pytestmark = pytest.mark.azure
_IMAGE = Path(__file__).resolve().parents[2] / "examples" / "red-square.png"


@pytest.fixture(scope="module")
def provider():
    if not os.environ.get("AZURE_ENDPOINT") or not os.environ.get("DEPLOYMENT_NAME"):
        pytest.skip("Set AZURE_ENDPOINT and DEPLOYMENT_NAME for live inference.")
    try:
        settings = AzureDecisionSettings()
    except ValidationError:
        pytest.fail("Invalid Azure settings. Verify .env.example.", pytrace=False)
    with MicrosoftDecisionProvider(settings) as adapter:
        yield adapter


def test_batch(provider):
    result = provider.decide(example_request("batch"))
    assert {name: answer.type for name, answer in result.answers.items()} == {
        "noul": "noul",
        "choice": "choice",
        "score": "score",
    }
    assert result.deployment == os.environ["DEPLOYMENT_NAME"]
    assert result.model


def test_image(provider):
    result = provider.decide(example_request("image", _IMAGE))
    assert result.answers["red_shape"].type == "noul"
