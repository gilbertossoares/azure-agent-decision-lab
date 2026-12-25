"""Typed inputs and outputs shared by decision providers."""

import base64
import binascii
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    JsonValue,
    StringConstraints,
    field_validator,
)

NonEmptyText = Annotated[str, StringConstraints(min_length=1)]
Probability = Annotated[float, Field(ge=0, le=1)]


class _RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, allow_inf_nan=False)


class NoulCriteria(_RequestModel):
    true: NonEmptyText
    false: NonEmptyText


class NoulQuestion(_RequestModel):
    type: Literal["noul"] = "noul"
    instructions: NonEmptyText
    criteria: NoulCriteria | None = None


class ChoiceQuestion(_RequestModel):
    type: Literal["choice"] = "choice"
    instructions: NonEmptyText
    criteria: Annotated[dict[NonEmptyText, NonEmptyText], Field(min_length=2)]


class ScoreQuestion(_RequestModel):
    type: Literal["score"] = "score"
    instructions: NonEmptyText
    criteria: Annotated[list[NonEmptyText], Field(min_length=2)]


Question = Annotated[NoulQuestion | ChoiceQuestion | ScoreQuestion, Field(discriminator="type")]


class ImageAsset(_RequestModel):
    type: Literal["image"] = "image"
    format: Literal["png", "jpeg"]
    data_base64: NonEmptyText = Field(repr=False)

    @field_validator("data_base64")
    @classmethod
    def validate_base64(cls, value: str) -> str:
        try:
            base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("Expected base64-encoded image bytes.") from None
        return value

    @classmethod
    def from_bytes(cls, data: bytes, *, format: Literal["png", "jpeg"]) -> "ImageAsset":
        return cls(format=format, data_base64=base64.b64encode(data).decode("ascii"))


class DecisionRequest(_RequestModel):
    state: str | dict[str, JsonValue] | list[JsonValue] = Field(repr=False)
    questions: Annotated[dict[NonEmptyText, Question], Field(min_length=1, repr=False)]
    assets: dict[NonEmptyText, ImageAsset] | None = Field(default=None, repr=False)


class _ResponseModel(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True, allow_inf_nan=False)


class NoulAnswer(_ResponseModel):
    type: Literal["noul"]
    noul: Probability


class ChoiceAnswer(_ResponseModel):
    type: Literal["choice"]
    choice: NonEmptyText
    probabilities: dict[str, Probability]
    confidence: Probability | None = None


class ScoreAnswer(_ResponseModel):
    type: Literal["score"]
    score: Annotated[FiniteFloat, Field(ge=0)]
    probabilities: dict[str, Probability]
    confidence: Probability | None = None
    legend: dict[str, str] | None = None


Answer = Annotated[NoulAnswer | ChoiceAnswer | ScoreAnswer, Field(discriminator="type")]


class TokenUsage(_ResponseModel):
    input_tokens: Annotated[int, Field(ge=0)] | None = None
    output_tokens: Annotated[int, Field(ge=0)] | None = None


class DecisionResult(_ResponseModel):
    answers: dict[str, Answer] = Field(repr=False)
    model: NonEmptyText
    deployment: NonEmptyText
    usage: TokenUsage | None = None
    latency_ms: Annotated[FiniteFloat, Field(ge=0)]
