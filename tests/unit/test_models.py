import pytest
from pydantic import ValidationError

from azure_agent_decision_lab.models import DecisionRequest, ImageAsset, NoulQuestion


@pytest.mark.parametrize(
    "question",
    [
        {"type": "freeform", "instructions": "Ask anything."},
        {"type": "noul", "instructions": "Does it apply?", "criteria": {"true": "Yes"}},
        {"type": "choice", "instructions": "Which?", "criteria": ["A", "B"]},
        {"type": "score", "instructions": "How much?", "criteria": {"0": "Low", "1": "High"}},
        {"type": "score", "instructions": "How much?", "criteria": ["Only level"]},
        {"type": "noul", "instructions": "Does it apply?", "threshold": 0.5},
    ],
)
def test_rejects_invalid_question(question):
    with pytest.raises(ValidationError):
        DecisionRequest.model_validate({"state": "Sample", "questions": {"test": question}})


def test_rejects_empty_question_map():
    with pytest.raises(ValidationError):
        DecisionRequest(state="Sample", questions={})


def test_rejects_unknown_request_fields():
    with pytest.raises(ValidationError):
        DecisionRequest.model_validate(
            {
                "state": "Sample",
                "questions": {"example": NoulQuestion(instructions="Is it?")},
                "authorization": True,
            }
        )


@pytest.mark.parametrize(
    "encoded", ["https://example.test/photo.png", "data:image/png;base64,YQ=="]
)
def test_rejects_non_base64_assets(encoded):
    with pytest.raises(ValidationError):
        ImageAsset(format="png", data_base64=encoded)
