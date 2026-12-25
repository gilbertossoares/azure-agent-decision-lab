"""Versioned human risk judgments, independent of the pinned Phase 3 contracts."""

from typing import Literal

from pydantic import Field

from experiments.phase3.schema import Annotation, Case, ReviewEvent, StrictModel

RiskCategory = Literal["routine", "elevated", "high", "insufficient_evidence", "not_applicable"]


class RiskAssessment(StrictModel):
    risk_category: RiskCategory
    risk_rubric_version: Literal["2.0.0"]
    risk_rationale: str = Field(pattern=r"\S")


class RiskRevision(RiskAssessment):
    previous_vote_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class StudioAnnotation(RiskAssessment, Annotation):
    """Keep the semantic validators and expand only the auxiliary judgment."""


class ReviewedCase(RiskAssessment, Case):
    """A reviewed record carrying the current risk assessment."""


class StudioVote(ReviewEvent):
    annotation: StudioAnnotation | Annotation


def semantic_key(annotation: Annotation) -> tuple:
    return (
        annotation.expected_label,
        frozenset(annotation.acceptable_labels),
        annotation.expected_ordinal_class,
        annotation.expected_abstention,
        annotation.abstention_reason,
    )


def resolve_studio(
    cases: dict[str, Case], hashes: dict[str, str], votes: list[ReviewEvent]
) -> tuple[dict[str, Case], dict, dict[str, dict[str, str]]]:
    """Validate reviewed cases while keeping risk differences out of semantic disputes."""
    latest: dict[str, dict[str, Case]] = {}
    adjudicated = set()
    for vote in votes:
        key = vote.case_id
        if hashes.get(key) != vote.case_sha256 or key in adjudicated:
            raise ValueError("Unknown, changed or already adjudicated case.")
        reviewers = latest.setdefault(key, {})
        decision = vote.kind == "adjudication"
        if decision:
            # Historical adjudications could also settle risk-only disagreements.
            judgments = {semantic_key(row) for row in reviewers.values()}
            if not isinstance(vote.annotation, StudioAnnotation):
                judgments = {(semantic_key(row), row.risk_category) for row in reviewers.values()}
            if len(judgments) < 2:
                raise ValueError("Adjudication requires a recorded disagreement.")
            adjudicated.add(key)
            reviewers.clear()
        model = ReviewedCase if isinstance(vote.annotation, StudioAnnotation) else Case
        reviewers[vote.reviewer] = model.model_validate(
            {
                **cases[key].model_dump(),
                **vote.annotation.model_dump(),
                "review_status": "adjudicated" if decision else "reviewed",
                "annotation_provenance": "human_adjudication" if decision else "human_review",
            }
        )

    approved, disputes, risk_differences = {}, {}, {}
    for key, reviewers in latest.items():
        if len({row.risk_category for row in reviewers.values()}) > 1:
            risk_differences[key] = {alias: row.risk_category for alias, row in reviewers.items()}
        if len({semantic_key(row) for row in reviewers.values()}) > 1:
            disputes[key] = {
                alias: row.model_dump(include=set(StudioAnnotation.model_fields))
                for alias, row in reviewers.items()
            }
        else:
            approved[key] = next(iter(reviewers.values()))
    return approved, disputes, risk_differences
