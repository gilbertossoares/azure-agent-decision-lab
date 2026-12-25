"""Apply evidence criteria and route unresolved questions across bounded provider stages."""

from dataclasses import dataclass
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, PositiveInt

from .errors import (
    DecisionAuthError,
    DecisionHTTPError,
    DecisionProviderError,
    DecisionRefusalError,
    DecisionResponseError,
    DecisionTimeoutError,
    DecisionTransportError,
    UnsupportedDecisionError,
)
from .evidence import DecisionEvidence, DecisionSource, ProviderResult, ProviderTiming, QuestionType
from .models import ChoiceQuestion, DecisionRequest, NonEmptyText, Probability, Question, TokenUsage

DecisionStatus = Literal[
    "accepted", "abstained", "fallback_required", "human_review_required", "failed"
]
ReviewStatus = Literal["abstained", "fallback_required", "human_review_required"]
Metric = Literal[
    "selected_probability",
    "proposition_probability",
    "provider_confidence",
    "calibrated_probability",
    "continuous_score",
]
StrategyName = Literal["direct", "confidence_based", "explicit_abstention", "cascade", "rule_first"]


class Threshold(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    metric: Metric
    minimum: FiniteFloat

    def model_post_init(self, _context) -> None:
        if self.metric != "continuous_score" and not 0 <= self.minimum <= 1:
            raise ValueError("A probability or confidence threshold must be between zero and one.")


class DecisionPolicy(BaseModel):
    """Evidence criteria for workflow routing."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    thresholds: dict[str, dict[QuestionType, Threshold]] = Field(default_factory=dict)
    abstention_labels: frozenset[str] = frozenset({"cannot_determine"})
    binary_cutoff: Probability = 0.5
    below_threshold: ReviewStatus = "fallback_required"
    missing_metric: ReviewStatus = "fallback_required"


class TokenPricing(BaseModel):
    """Estimated USD rates for a declared provider and model."""

    input_per_million: FiniteFloat = Field(ge=0)
    output_per_million: FiniteFloat = Field(ge=0)
    source: NonEmptyText

    def estimate(self, usage: TokenUsage | None) -> float | None:
        if usage is None:
            return None
        if (self.input_per_million and usage.input_tokens is None) or (
            self.output_per_million and usage.output_tokens is None
        ):
            return None
        return (
            self.input_per_million * (usage.input_tokens or 0)
            + self.output_per_million * (usage.output_tokens or 0)
        ) / 1_000_000


@dataclass(frozen=True)
class DecisionStrategy:
    kind: StrategyName
    providers: tuple[DecisionSource, ...]
    max_depth: int = 1
    fallback_on_abstention: bool = False

    def __post_init__(self) -> None:
        if not self.providers or self.max_depth < 1:
            raise ValueError("A strategy requires at least one provider and a positive depth.")
        if self.kind in {"direct", "confidence_based", "explicit_abstention"} and (
            len(self.providers) != 1 or self.max_depth != 1
        ):
            raise ValueError("This strategy uses exactly one provider.")

    @classmethod
    def direct(cls, provider: DecisionSource) -> "DecisionStrategy":
        return cls("direct", (provider,))

    @classmethod
    def confidence_based(cls, provider: DecisionSource) -> "DecisionStrategy":
        return cls("confidence_based", (provider,))

    @classmethod
    def explicit_abstention(cls, provider: DecisionSource) -> "DecisionStrategy":
        return cls("explicit_abstention", (provider,))

    @classmethod
    def cascade(
        cls, *providers: DecisionSource, max_depth: int = 2, fallback_on_abstention: bool = False
    ) -> "DecisionStrategy":
        return cls("cascade", providers, max_depth, fallback_on_abstention)

    @classmethod
    def rule_first(cls, rules: DecisionSource, semantic: DecisionSource) -> "DecisionStrategy":
        return cls("rule_first", (rules, semantic), max_depth=2)


class TraceOptions(BaseModel):
    include_evidence: bool = False
    allowed_labels: frozenset[str] = frozenset()


class QuestionOutcome(BaseModel):
    status: DecisionStatus
    reason: str
    evidence: DecisionEvidence | None = None
    provider_id: str
    model_id: str | None = None


class QuestionTrace(BaseModel):
    index: int
    status: DecisionStatus
    reason: str
    threshold: Threshold | None = None
    fallback_to_stage: int | None = None
    raw_evidence: dict | None = None
    normalized_evidence: dict | None = None


class ProviderTrace(BaseModel):
    provider_id: str
    stage: PositiveInt
    timing: ProviderTiming
    usage: TokenUsage | None = None
    estimated_cost_usd: float | None = None
    error_category: str | None = None
    questions: list[QuestionTrace]


class DecisionTrace(BaseModel):
    correlation_id: str
    strategy: StrategyName
    strategy_version: str = "1"
    stages: list[ProviderTrace]
    final_status: DecisionStatus
    engine_ms: float
    policy_status: Literal["allow", "deny", "require_approval"] | None = None
    policy_reason: str | None = None
    policy_ms: float | None = None
    workflow_ms: float | None = None


class DecisionOutcome(BaseModel):
    status: DecisionStatus
    questions: dict[str, QuestionOutcome] = Field(repr=False)
    trace: DecisionTrace
    provider_results: tuple[ProviderResult, ...] = Field(exclude=True, repr=False)


def _normalize(evidence: DecisionEvidence, policy: DecisionPolicy) -> DecisionEvidence:
    selected = evidence.selected_class
    probability = evidence.selected_probability
    if evidence.question_type == "noul" and evidence.proposition_probability is not None:
        yes = evidence.proposition_probability
        selected = yes >= policy.binary_cutoff if selected is None else selected
        if probability is None:
            probability = yes if selected is True else 1 - yes
    explicit = evidence.explicit_abstention or (
        isinstance(selected, str) and selected in policy.abstention_labels
    )
    return evidence.model_copy(
        update={
            "selected_class": selected,
            "selected_probability": probability,
            "explicit_abstention": explicit,
        }
    )


def _disposition(
    evidence: DecisionEvidence,
    threshold: Threshold | None,
    policy: DecisionPolicy,
    *,
    require_threshold: bool,
) -> tuple[DecisionStatus, str]:
    if evidence.explicit_abstention:
        return "abstained", "explicit_abstention"
    if evidence.abstention_reason is not None:
        return "abstained", evidence.abstention_reason
    if evidence.selected_class is None and evidence.continuous_score is None:
        return "failed", "missing_decision"
    if threshold is None:
        if require_threshold:
            return policy.missing_metric, "threshold_not_configured"
        return "accepted", "decision_available"
    value = getattr(evidence, threshold.metric)
    if value is None:
        return policy.missing_metric, "threshold_metric_missing"
    if value < threshold.minimum:
        return policy.below_threshold, "below_threshold"
    return "accepted", "threshold_met"


def _projection(evidence: DecisionEvidence, options: TraceOptions) -> dict | None:
    if not options.include_evidence:
        return None
    fields = evidence.model_dump(
        include={
            "question_type",
            "selected_probability",
            "proposition_probability",
            "provider_confidence",
            "self_reported_confidence",
            "continuous_score",
            "most_probable_ordinal_class",
            "calibrated_probability",
            "explicit_abstention",
            "abstention_reason",
        },
        exclude_none=True,
    )
    label = evidence.selected_class
    if isinstance(label, bool) or (label is not None and label in options.allowed_labels):
        fields["selected_class"] = label
    if evidence.probability_distribution is not None:
        fields["probability_distribution"] = {
            key: value
            for key, value in evidence.probability_distribution.items()
            if key in options.allowed_labels
            or (evidence.question_type == "score" and key.isascii() and key.isdecimal())
            or (evidence.question_type == "noul" and key in {"true", "false"})
        }
    return fields


def _validate_evidence(question: Question, evidence: DecisionEvidence) -> None:
    if question.type != evidence.question_type:
        raise DecisionResponseError("The provider returned a different question type.")
    label = evidence.selected_class
    distribution = evidence.probability_distribution
    if isinstance(question, ChoiceQuestion) and (
        (label is not None and label not in question.criteria)
        or (distribution is not None and distribution.keys() != question.criteria.keys())
    ):
        raise DecisionResponseError("The evidence options do not match the submitted choices.")
    if question.type == "noul" and (
        (label is not None and not isinstance(label, bool))
        or (distribution is not None and distribution.keys() != {"true", "false"})
    ):
        raise DecisionResponseError("The evidence options do not match a binary question.")
    if question.type == "score" and (
        label is not None
        or (
            evidence.continuous_score is not None
            and not 0 <= evidence.continuous_score <= len(question.criteria) - 1
        )
        or (
            distribution is not None
            and distribution.keys() != {str(index) for index in range(len(question.criteria))}
        )
        or (
            evidence.most_probable_ordinal_class is not None
            and evidence.most_probable_ordinal_class >= len(question.criteria)
        )
    ):
        raise DecisionResponseError("The score evidence is outside the submitted rubric.")


def _category(error: Exception) -> str:
    if isinstance(error, DecisionHTTPError):
        return "rate_limited" if error.status_code == 429 else "http"
    return {
        DecisionAuthError: "authentication",
        DecisionTimeoutError: "timeout",
        DecisionTransportError: "transport",
        DecisionResponseError: "response_contract",
        DecisionRefusalError: "refusal",
        UnsupportedDecisionError: "unsupported",
    }.get(type(error), "provider_error")


class DecisionEngine:
    def __init__(
        self,
        *,
        pricing: dict[tuple[str, str], TokenPricing] | None = None,
        trace_options: TraceOptions | None = None,
    ) -> None:
        self._pricing = dict(pricing or {})
        self._trace_options = trace_options or TraceOptions()

    def decide(
        self,
        request: DecisionRequest,
        *,
        scenario: str,
        strategy: DecisionStrategy,
        policy: DecisionPolicy | None = None,
    ) -> DecisionOutcome:
        started = perf_counter()
        policy = policy or DecisionPolicy()
        selected_thresholds = (
            {}
            if strategy.kind in {"direct", "explicit_abstention"}
            else policy.thresholds.get(scenario, {})
        )
        pending = dict(request.questions)
        indices = {name: index for index, name in enumerate(pending)}
        outcomes: dict[str, QuestionOutcome] = {}
        traces = []
        results = []

        for stage, provider in enumerate(strategy.providers[: strategy.max_depth], start=1):
            if not pending:
                break
            has_later_stage = stage < min(len(strategy.providers), strategy.max_depth)
            submitted = request.model_copy(update={"questions": pending})
            stage_started = perf_counter()
            thresholds = {
                name: selected_thresholds.get(question.type) for name, question in pending.items()
            }
            try:
                result = provider.evaluate(submitted)
                if (
                    result.provider_id != provider.provider_id
                    or result.answers.keys() != pending.keys()
                ):
                    raise DecisionResponseError("Provider identity or answer names did not match.")
                for name, question in pending.items():
                    _validate_evidence(question, result.answers[name])
            except Exception as error:
                category = _category(error)
                next_status = "human_review_required" if category == "refusal" else "failed"
                question_traces = []
                for name in pending:
                    outcomes[name] = QuestionOutcome(
                        status=next_status, reason=category, provider_id=provider.provider_id
                    )
                    question_traces.append(
                        QuestionTrace(
                            index=indices[name],
                            status=next_status,
                            reason=category,
                            threshold=thresholds[name],
                            fallback_to_stage=(
                                stage + 1 if has_later_stage and next_status == "failed" else None
                            ),
                        )
                    )
                known_error = error if isinstance(error, DecisionProviderError) else None
                measurement = known_error.provider_timing if known_error else None
                usage = known_error.usage if known_error else None
                failed_model = known_error.model_id if known_error else None
                price = self._pricing.get((provider.provider_id, failed_model or ""))
                traces.append(
                    ProviderTrace(
                        provider_id=provider.provider_id,
                        stage=stage,
                        timing=measurement
                        or ProviderTiming(provider_ms=(perf_counter() - stage_started) * 1000),
                        usage=usage,
                        estimated_cost_usd=price.estimate(usage) if price else None,
                        error_category=category,
                        questions=question_traces,
                    )
                )
                if next_status == "human_review_required":
                    break
                continue

            results.append(result)
            question_traces = []
            remaining = {}
            for name, raw in result.answers.items():
                evidence = _normalize(raw, policy)
                threshold = thresholds[name]
                apply_threshold = not (strategy.kind == "rule_first" and stage == 1)
                status, reason = _disposition(
                    evidence,
                    threshold if apply_threshold else None,
                    policy,
                    require_threshold=strategy.kind == "confidence_based",
                )
                if has_later_stage and (
                    status in {"fallback_required", "failed"}
                    or (
                        status == "abstained"
                        and (strategy.fallback_on_abstention or reason == "no_rule_match")
                    )
                ):
                    remaining[name] = pending[name]
                outcomes[name] = QuestionOutcome(
                    status=status,
                    reason=reason,
                    evidence=evidence,
                    provider_id=result.provider_id,
                    model_id=result.model_id,
                )
                question_traces.append(
                    QuestionTrace(
                        index=indices[name],
                        status=status,
                        reason=reason,
                        threshold=threshold if apply_threshold else None,
                        fallback_to_stage=stage + 1 if name in remaining else None,
                        raw_evidence=_projection(raw, self._trace_options),
                        normalized_evidence=_projection(evidence, self._trace_options),
                    )
                )
            pending = remaining
            price = self._pricing.get((result.provider_id, result.model_id))
            traces.append(
                ProviderTrace(
                    provider_id=result.provider_id,
                    stage=stage,
                    timing=result.timing,
                    usage=result.usage,
                    estimated_cost_usd=price.estimate(result.usage) if price else None,
                    questions=question_traces,
                )
            )

        priority: tuple[DecisionStatus, ...] = (
            "failed",
            "human_review_required",
            "fallback_required",
            "abstained",
            "accepted",
        )
        observed = {outcome.status for outcome in outcomes.values()}
        status = next(value for value in priority if value in observed)
        trace = DecisionTrace(
            correlation_id=str(uuid4()),
            strategy=strategy.kind,
            stages=traces,
            final_status=status,
            engine_ms=(perf_counter() - started) * 1000,
        )
        return DecisionOutcome(
            status=status,
            questions={name: outcomes[name] for name in request.questions},
            trace=trace,
            provider_results=tuple(results),
        )
