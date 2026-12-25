"""Append-only human review, exclusions, referrals, and audit resolutions."""

import fcntl
import json
import os
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from experiments.phase3.dataset import digest, read_rows, validate
from experiments.phase3.schema import Annotation, Case, Identifier, ReviewEvent, StrictModel

from .audit import assignments_for
from .risk import RiskRevision, StudioAnnotation, StudioVote, resolve_studio, semantic_key

Kind = Literal[
    "review",
    "risk_revision",
    "adjudication",
    "invalid",
    "reject",
    "refer",
    "resolve_issue",
    "link_families",
]
Resolution = Literal["distinct", "related", "excluded"]


class Submission(StrictModel):
    subject: Identifier
    reviewer: Identifier
    kind: Kind
    attest_human: Literal[True]
    annotation: StudioAnnotation | Annotation | None = None
    risk_revision: RiskRevision | None = None
    note: str = ""
    evidence: list[str] = Field(default_factory=list)
    resolution: Resolution | None = None
    related_family: Identifier | None = None

    @model_validator(mode="after")
    def required_fields(self) -> Self:
        if (self.annotation is not None) != (self.kind in {"review", "adjudication"}):
            raise ValueError("Only a review or adjudication carries an annotation.")
        if (self.risk_revision is not None) != (self.kind == "risk_revision"):
            raise ValueError("Risk revisions require a separate assessment.")
        if self.kind == "risk_revision" and self.evidence:
            raise ValueError("A risk revision cannot replace semantic evidence.")
        if self.kind not in {"review", "risk_revision"} and not self.note.strip():
            raise ValueError("This action needs a documented reason.")
        if self.kind in {"invalid", "reject"} and not self.evidence:
            raise ValueError("Identify the state fields supporting this decision.")
        if (self.resolution is not None) != (self.kind == "resolve_issue"):
            raise ValueError("An audit resolution needs an explicit disposition.")
        if (self.related_family is not None) != (self.kind == "link_families"):
            raise ValueError("A family link needs the other family identifier.")
        return self


class Event(Submission):
    timestamp_utc: datetime
    source_sha256: str


@dataclass
class Snapshot:
    events: list[Event]
    votes: list[ReviewEvent]
    approved: dict[str, Case]
    disputed: dict
    risk_differences: dict[str, dict[str, str]]
    rejected: dict[str, Event]
    invalid: dict[str, Event]
    referrals: dict[str, Event]
    resolutions: dict[str, Event]

    def status(self, case_id: str) -> str:
        for name, rows in (
            ("rejected", self.rejected),
            ("invalid", self.invalid),
            ("conflict", self.disputed),
            ("referred", self.referrals),
        ):
            if case_id in rows:
                return name
        case = self.approved.get(case_id)
        return case.review_status if case else "candidate"


class ReviewStore:
    def __init__(
        self,
        candidates: Path,
        preview: Path,
        audit: Path,
        journal: Path,
        legacy: Path | None = None,
    ) -> None:
        self.journal = journal
        self.legacy = legacy
        self.candidate_hash = digest(candidates.read_bytes())
        self.preview_hash = digest(preview.read_bytes())
        self.audit_hash = digest(audit.read_bytes())
        self.audit = json.loads(audit.read_bytes())
        if (
            self.audit["candidate_sha256"] != self.candidate_hash
            or self.audit["preview_sha256"] != self.preview_hash
        ):
            raise ValueError("Generate an audit for the selected candidate and preview files.")
        rows = read_rows(candidates, Case)
        validate(rows, candidates_only=True)
        self.cases = {case.case_id: case for case in rows}
        self.assignments = assignments_for(
            rows, json.loads(preview.read_bytes()), self.candidate_hash
        )
        self.issues = {row["id"]: row for row in self.audit["issues"]}
        self.families = {case.semantic_family_id for case in rows}
        self.case_hashes = {row.case_id: digest(row.model_dump_json().encode()) for row in rows}

    def source(self, submission: Submission) -> str:
        if submission.kind == "resolve_issue":
            if submission.subject not in self.issues:
                raise ValueError("Unknown audit issue.")
            return self.audit_hash
        if submission.subject not in self.cases:
            raise ValueError("Unknown case.")
        return self.case_hashes[submission.subject]

    def snapshot(self, events: list[Event] | None = None) -> Snapshot:
        votes = (
            read_rows(self.legacy, ReviewEvent)
            if self.legacy is not None and self.legacy.exists()
            else []
        )
        if events is None:
            events = []
            if self.journal.exists():
                with self.journal.open(encoding="utf-8") as handle:
                    fcntl.flock(handle, fcntl.LOCK_SH)
                    events = [Event.model_validate_json(line) for line in handle if line.strip()]
        rejected: dict[str, Event] = {}
        invalid: dict[str, Event] = {}
        referrals: dict[str, Event] = {}
        resolutions: dict[str, Event] = {}
        previous = {(vote.case_id, vote.reviewer): i for i, vote in enumerate(votes)}
        closed = {vote.case_id for vote in votes if vote.kind == "adjudication"}
        for event in events:
            subject, kind = event.subject, event.kind
            if event.source_sha256 != self.source(event):
                raise ValueError("An event refers to changed source data.")
            if kind == "resolve_issue":
                resolutions[subject] = event
                continue
            if kind == "link_families":
                if (
                    event.related_family not in self.families
                    or event.related_family == self.cases[subject].semantic_family_id
                    or self.cases[subject].scenario
                    != next(
                        case.scenario
                        for case in self.cases.values()
                        if case.semantic_family_id == event.related_family
                    )
                ):
                    raise ValueError("Link two distinct families from the same scenario.")
                continue
            if subject in rejected:
                raise ValueError("A rejected case requires a new dataset version to reopen.")
            case = self.cases[subject]
            if not set(event.evidence) <= case.state.keys():
                raise ValueError("Select evidence fields present in the case.")
            if kind == "risk_revision":
                index = previous.get((subject, event.reviewer))
                if index is None or subject in closed or subject in invalid:
                    raise ValueError("An active independent review by this reviewer is required.")
                prior = votes[index]
                revision = event.risk_revision
                assert revision is not None
                if revision.previous_vote_sha256 != digest(prior.model_dump_json().encode()):
                    raise ValueError("Review changed. Reopen the case before revising risk.")
                updated = StudioAnnotation.model_validate(
                    {
                        **prior.annotation.model_dump(),
                        **revision.model_dump(exclude={"previous_vote_sha256"}),
                    }
                )
                # Project the change onto the same vote without adding a semantic vote.
                votes[index] = StudioVote(
                    **prior.model_dump(exclude={"annotation", "timestamp_utc"}),
                    timestamp_utc=event.timestamp_utc,
                    annotation=updated,
                )
                continue
            if kind == "reject":
                rejected[subject] = event
                invalid.pop(subject, None)
                referrals.pop(subject, None)
            elif kind == "invalid":
                invalid[subject] = event
            elif kind == "refer":
                referrals[subject] = event
            else:
                if (
                    (subject, event.reviewer) in previous or subject in invalid
                ) and not event.note.strip():
                    raise ValueError("Revisions and corrections need a documented reason.")
                assert event.annotation is not None
                previous[subject, event.reviewer] = len(votes)
                if kind == "adjudication":
                    closed.add(subject)
                votes.append(
                    StudioVote(
                        case_id=subject,
                        case_sha256=self.case_hashes[subject],
                        reviewer=event.reviewer,
                        kind=kind,
                        timestamp_utc=event.timestamp_utc,
                        annotation=event.annotation,
                    )
                )
                invalid.pop(subject, None)
                referral = referrals.get(subject)
                if referral and (referral.reviewer != event.reviewer or kind == "adjudication"):
                    referrals.pop(subject)
        approved, disputed, risk_differences = resolve_studio(self.cases, self.case_hashes, votes)
        return Snapshot(
            events,
            votes,
            approved,
            disputed,
            risk_differences,
            rejected,
            invalid,
            referrals,
            resolutions,
        )

    def append(self, submission: Submission) -> Snapshot:
        if submission.annotation is not None and not isinstance(
            submission.annotation, StudioAnnotation
        ):
            raise ValueError("New annotations require risk rubric 2.0.0 and a risk rationale.")
        event = Event(
            **submission.model_dump(),
            timestamp_utc=datetime.now(UTC),
            source_sha256=self.source(submission),
        )
        with self.journal.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.seek(0)
            history = [Event.model_validate_json(line) for line in handle if line.strip()]
            snapshot = self.snapshot([*history, event])
            handle.write(event.model_dump_json() + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return snapshot

    def progress(self, snapshot: Snapshot, keys: set[str] | None = None) -> dict:
        if keys is None:
            keys = set(self.cases)
        by_scenario: dict[str, Counter] = {}
        families: dict[str, list[str]] = {}
        for key, case in self.cases.items():
            if key not in keys:
                continue
            status = snapshot.status(key)
            by_scenario.setdefault(case.scenario, Counter())[status] += 1
            families.setdefault(case.semantic_family_id, []).append(status)
        return {
            "total": len(keys),
            "status": dict(Counter(snapshot.status(key) for key in keys)),
            "families": len(families),
            "families_complete": sum(
                all(status in {"reviewed", "adjudicated", "rejected"} for status in values)
                for values in families.values()
            ),
            "by_scenario": by_scenario,
            "audit_pending": len(self.issues.keys() - snapshot.resolutions.keys()),
            "audit_flagged_cases": len(keys & self.audit["case_flags"].keys()),
        }

    def blind(self, case_id: str) -> dict:
        case = self.cases[case_id]
        return {
            "case_id": case_id,
            "family": case.semantic_family_id,
            "scenario": case.scenario,
            "language": case.language,
            "state": case.state,
            "question": case.question,
            "available_options": case.available_options,
        }

    def comparison(self, case_id: str, reviewer: str, snapshot: Snapshot) -> dict:
        votes = [
            vote for vote in snapshot.votes if vote.case_id == case_id and vote.reviewer == reviewer
        ]
        if not any(vote.kind == "review" for vote in votes):
            raise PermissionError("Record an independent annotation before opening comparison.")
        case = self.cases[case_id]
        candidate = Annotation.model_validate(case.model_dump(include=set(Annotation.model_fields)))
        latest = votes[-1].annotation
        semantic_match = semantic_key(candidate) == semantic_key(latest)
        risk_match = candidate.risk_category == latest.risk_category
        return {
            "candidate": candidate.model_dump(),
            "risk_differences": snapshot.risk_differences.get(case_id),
            "semantic_agreement": semantic_match,
            "risk_agreement": risk_match,
            "can_revise_risk": case_id not in snapshot.invalid
            and case_id not in snapshot.rejected
            and not any(
                vote.case_id == case_id and vote.kind == "adjudication" for vote in snapshot.votes
            ),
            "previous_vote_sha256": digest(votes[-1].model_dump_json().encode()),
            "risk_history": [
                {
                    "timestamp_utc": event.timestamp_utc.isoformat(),
                    "kind": event.kind,
                    "category": assessment.risk_category,
                    "rubric": getattr(assessment, "risk_rubric_version", "legacy-unversioned"),
                    "rationale": getattr(assessment, "risk_rationale", None),
                }
                for event in snapshot.events
                if event.subject == case_id
                and event.reviewer == reviewer
                and (assessment := event.risk_revision or event.annotation)
            ],
            "human": latest.model_dump(),
            "canonical_agreement": candidate.expected_label == latest.expected_label,
            "agreement": semantic_match and risk_match,
            "history": [vote.model_dump(mode="json") for vote in votes],
            "conflicting_votes": snapshot.disputed.get(case_id),
            "quality_flags": self.audit["case_flags"].get(case_id, []),
        }
