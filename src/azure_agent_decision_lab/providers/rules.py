"""Versioned deterministic classification rules for text or structured input."""

from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from ..errors import UnsupportedDecisionError
from ..evidence import DecisionEvidence, ProviderResult, ProviderTiming
from ..models import ChoiceQuestion, DecisionRequest, NonEmptyText

_MISSING = object()


class RuleCondition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    path: tuple[str, ...] = ()
    operator: Literal["equals", "contains"]
    value: JsonValue = Field(repr=False)

    @model_validator(mode="after")
    def validate_operator(self) -> "RuleCondition":
        if self.operator == "contains" and (not isinstance(self.value, str) or not self.value):
            raise ValueError("The contains operator requires a nonempty string.")
        return self

    def matches(self, state: JsonValue) -> bool:
        actual = state
        for name in self.path:
            actual = actual.get(name, _MISSING) if isinstance(actual, dict) else _MISSING
        if self.operator == "equals":
            return type(actual) is type(self.value) and actual == self.value
        return isinstance(actual, str) and self.value.casefold() in actual.casefold()


class ClassificationRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    id: NonEmptyText
    question: NonEmptyText
    selected_class: str | bool
    conditions: tuple[RuleCondition, ...] = Field(min_length=1, repr=False)


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    version: NonEmptyText
    rules: tuple[ClassificationRule, ...] = Field(repr=False)

    @model_validator(mode="after")
    def unique_ids(self) -> "RuleSet":
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError("Rule identifiers must be unique.")
        return self


class DeterministicRuleProvider:
    provider_id = "deterministic_rules"

    def __init__(self, rules: RuleSet) -> None:
        self._rules = rules

    def evaluate(self, request: DecisionRequest) -> ProviderResult:
        started = perf_counter()
        if request.assets or any(
            question.type == "score" for question in request.questions.values()
        ):
            raise UnsupportedDecisionError("Rules support text and JSON with Noul or Choice.")
        answers = {}
        for name, question in request.questions.items():
            rules = [
                rule
                for rule in self._rules.rules
                if rule.question == name and all(c.matches(request.state) for c in rule.conditions)
            ]
            if not rules:
                answers[name] = DecisionEvidence(
                    question_type=question.type,
                    abstention_reason="no_rule_match",
                )
                continue
            selected = rules[0].selected_class
            if (isinstance(question, ChoiceQuestion) and selected not in question.criteria) or (
                question.type == "noul" and not isinstance(selected, bool)
            ):
                raise UnsupportedDecisionError("The rule label is incompatible with the question.")
            answers[name] = DecisionEvidence(
                question_type=question.type,
                selected_class=selected,
                matched_rule_ids=tuple(rule.id for rule in rules),
            )
        return ProviderResult(
            provider_id=self.provider_id,
            model_id=self._rules.version,
            answers=answers,
            timing=ProviderTiming(provider_ms=(perf_counter() - started) * 1000),
        )
