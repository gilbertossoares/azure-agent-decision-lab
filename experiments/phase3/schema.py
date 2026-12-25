"""Versioned contracts for Phase 3 candidates and human review."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from azure_agent_decision_lab.models import ChoiceQuestion, DecisionRequest, NonEmptyText

VERSION = "0.1.0"
ABSTAIN = "cannot_determine"
Scenario = Literal["agent_routing", "tool_gate", "incident_priority", "adaptive_rag"]
Difficulty = Literal["clear", "complex", "ambiguous", "insufficient", "out_of_domain", "perturbed"]
Language = Literal["en-US", "pt-BR"]
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")]
ORDINAL = ("routine", "limited", "major", "critical")
CLASSES = {
    "agent_routing": ("billing", "access", "workspace", ABSTAIN),
    "tool_gate": ("low_risk", "risk", ABSTAIN),
    "incident_priority": (*ORDINAL, ABSTAIN),
    "adaptive_rag": ("answer", "retrieve", "clarify", ABSTAIN),
}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Annotation(StrictModel):
    expected_label: NonEmptyText
    acceptable_labels: list[NonEmptyText] = Field(default_factory=list)
    expected_ordinal_class: Annotated[int, Field(ge=0, le=3)] | None = None
    expected_abstention: bool
    abstention_reason: (
        Literal["insufficient_evidence", "out_of_domain", "unresolved_conflict"] | None
    ) = None
    risk_category: Literal["routine", "elevated", "high"]
    evidence: list[NonEmptyText] = Field(min_length=1)
    annotation_rationale: NonEmptyText

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if self.expected_abstention != (self.expected_label == ABSTAIN):
            raise ValueError("The canonical class must agree with the abstention flag.")
        if self.expected_abstention != (self.abstention_reason is not None):
            raise ValueError("Only a required abstention has an abstention reason.")
        labels = self.acceptable_labels
        if (
            len(labels) != len(set(labels))
            or self.expected_label in labels
            or ABSTAIN in labels
            or (self.expected_abstention and labels)
        ):
            raise ValueError("Alternatives must be unique substantive classes.")
        return self


class Case(Annotation):
    case_id: Identifier
    scenario: Scenario
    semantic_family_id: Identifier
    language: Language
    state: dict[NonEmptyText, NonEmptyText] = Field(min_length=1, repr=False)
    question: NonEmptyText
    question_type: Literal["choice"] = "choice"
    available_options: dict[NonEmptyText, NonEmptyText]
    difficulty: Difficulty
    variant_kind: Literal["base", "translation", "paraphrase", "contrast", "typo"]
    annotation_provenance: Literal["synthetic_template", "human_review", "human_adjudication"]
    review_status: Literal["candidate", "reviewed", "adjudicated"]
    dataset_version: Identifier

    @model_validator(mode="after")
    def contract(self) -> Self:
        options = CLASSES[self.scenario]
        if tuple(self.available_options) != options:
            raise ValueError("Option identifiers and presentation order must match the scenario.")
        if not {self.expected_label, *self.acceptable_labels} <= self.available_options.keys():
            raise ValueError("Labels must be options offered by the question.")
        ordinal = (
            ORDINAL.index(self.expected_label)
            if (self.scenario == "incident_priority" and self.expected_label in ORDINAL)
            else None
        )
        if ordinal != self.expected_ordinal_class:
            raise ValueError("The ordinal class must match the canonical incident label.")
        if not set(self.evidence) <= self.state.keys():
            raise ValueError("Evidence must refer to fields of the state.")
        if (
            self.annotation_provenance
            != {
                "candidate": "synthetic_template",
                "reviewed": "human_review",
                "adjudicated": "human_adjudication",
            }[self.review_status]
        ):
            raise ValueError("Annotation provenance does not match the review status.")
        return self

    def request(self) -> DecisionRequest:
        return DecisionRequest(
            state=self.state,
            questions={
                "decision": ChoiceQuestion(
                    instructions=self.question,
                    criteria=self.available_options,
                )
            },
        )


class ReviewEvent(StrictModel):
    case_id: Identifier
    case_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    reviewer: Identifier
    kind: Literal["review", "adjudication"]
    timestamp_utc: datetime
    annotation: Annotation

    @model_validator(mode="after")
    def utc_timestamp(self) -> Self:
        if self.timestamp_utc.utcoffset() is None or self.timestamp_utc.utcoffset().total_seconds():
            raise ValueError("Review timestamps must be UTC.")
        return self
