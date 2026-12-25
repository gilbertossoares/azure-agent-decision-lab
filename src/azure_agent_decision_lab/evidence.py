"""Provider-neutral evidence alongside the original System One contracts."""

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, NonNegativeInt

from .models import (
    ChoiceAnswer,
    DecisionRequest,
    DecisionResult,
    NonEmptyText,
    NoulAnswer,
    Probability,
    TokenUsage,
)

QuestionType = Literal["noul", "choice", "score"]


class ProviderTiming(BaseModel):
    initialization_ms: FiniteFloat | None = None
    credential_acquisition_ms: FiniteFloat | None = None
    request_number: NonNegativeInt | None = None
    provider_ms: FiniteFloat


class DecisionEvidence(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    question_type: QuestionType
    selected_class: str | bool | None = None
    selected_probability: Probability | None = None
    proposition_probability: Probability | None = None
    provider_confidence: Probability | None = None
    self_reported_confidence: Probability | None = None
    probability_distribution: dict[str, Probability] | None = Field(default=None, repr=False)
    continuous_score: FiniteFloat | None = None
    most_probable_ordinal_class: NonNegativeInt | None = None
    calibrated_probability: Probability | None = None
    explicit_abstention: bool = False
    abstention_reason: Literal["no_rule_match"] | None = None
    matched_rule_ids: tuple[str, ...] = ()


class ProviderResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    provider_id: NonEmptyText
    model_id: NonEmptyText
    deployment: str | None = None
    answers: dict[str, DecisionEvidence] = Field(repr=False)
    usage: TokenUsage | None = None
    timing: ProviderTiming
    legacy_result: DecisionResult | None = Field(default=None, exclude=True, repr=False)


class DecisionSource(Protocol):
    @property
    def provider_id(self) -> str: ...

    def evaluate(self, request: DecisionRequest) -> ProviderResult: ...


def from_system_one(
    result: DecisionResult, *, provider_id: str, timing: ProviderTiming | None = None
) -> ProviderResult:
    answers = {}
    for name, answer in result.answers.items():
        if isinstance(answer, NoulAnswer):
            evidence = DecisionEvidence(question_type="noul", proposition_probability=answer.noul)
        elif isinstance(answer, ChoiceAnswer):
            evidence = DecisionEvidence(
                question_type="choice",
                selected_class=answer.choice,
                selected_probability=answer.probabilities.get(answer.choice),
                provider_confidence=answer.confidence,
                probability_distribution=answer.probabilities,
            )
        else:
            highest = max(answer.probabilities.values(), default=None)
            modes = [int(key) for key, p in answer.probabilities.items() if p == highest]
            evidence = DecisionEvidence(
                question_type="score",
                continuous_score=answer.score,
                provider_confidence=answer.confidence,
                probability_distribution=answer.probabilities,
                most_probable_ordinal_class=modes[0] if len(modes) == 1 else None,
            )
        answers[name] = evidence
    return ProviderResult(
        provider_id=provider_id,
        model_id=result.model,
        deployment=result.deployment,
        answers=answers,
        usage=result.usage,
        timing=timing or ProviderTiming(provider_ms=result.latency_ms),
        legacy_result=result,
    )
