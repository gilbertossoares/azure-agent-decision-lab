"""Execute planned calls and persist each attempt before and after inference."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter, sleep

from azure_agent_decision_lab.errors import (
    DecisionAuthError,
    DecisionHTTPError,
    DecisionProviderError,
    DecisionResponseError,
    DecisionTimeoutError,
    DecisionTransportError,
)
from azure_agent_decision_lab.models import Answer, NoulAnswer
from azure_agent_decision_lab.provider import DecisionProvider

from ..plan import Group, Job, Plan, Profile
from .journal import TERMINAL, Journal


def normalize_answer(answer: Answer) -> dict:
    if isinstance(answer, NoulAnswer):
        return {"question_type": answer.type, "prediction": answer.noul}
    return {
        "question_type": answer.type,
        "prediction": answer.choice if answer.type == "choice" else answer.score,
        "probability_distribution": dict(sorted(answer.probabilities.items())),
    }


def error_category(error: DecisionProviderError) -> str:
    if isinstance(error, DecisionHTTPError):
        return "rate_limited" if error.status_code == 429 else "http"
    categories = {
        DecisionAuthError: "authentication",
        DecisionResponseError: "contract",
        DecisionTimeoutError: "timeout",
        DecisionTransportError: "transport",
    }
    return categories.get(type(error), "provider")


class Execution:
    def __init__(
        self,
        provider: DecisionProvider,
        journal: Journal,
        profile: Profile,
        *,
        run_id: str,
        deployment: str,
    ) -> None:
        self.provider = provider
        self.journal = journal
        self.profile = profile
        self.run_id = run_id
        self.deployment = deployment

    def call(self, job: Job) -> None:
        previous = self.journal.requests.get(job.id)
        if previous and previous["status"] in TERMINAL:
            return

        event = {
            "event": "request",
            "experiment_id": job.experiment_id,
            "run_id": self.run_id,
            "job_id": job.id,
            "case_id": job.case_id,
            "domain": job.domain,
            "stratum": job.stratum,
            "variant": job.variant,
            "group_id": job.group_id,
            "round": job.round,
            "provider": "microsoft_foundry",
            "deployment": self.deployment,
            "request_hash": job.request_hash,
            "question_types": {
                name: question.type for name, question in job.request.questions.items()
            },
        }
        if previous and previous["status"] == "started":
            self.journal.record(
                {
                    **event,
                    "attempt_count": previous["attempt_count"],
                    "status": "interrupted",
                    "error_category": "outcome_unknown",
                }
            )
            return

        prior = previous["attempt_count"] if previous else 0
        for attempt in range(prior + 1, self.profile.max_attempts + 1):
            if attempt > 1:
                sleep(min(60, self.profile.retry_backoff_seconds * 2 ** min(attempt - 2, 6)))
            attempt_event = {**event, "attempt_count": attempt}
            self.journal.start(attempt_event)
            started = perf_counter()
            try:
                result = self.provider.decide(job.request)
            except DecisionProviderError as error:
                category = error_category(error)
                retry = category == "rate_limited" and attempt < self.profile.max_attempts
                self.journal.record(
                    {
                        **attempt_event,
                        "status": "retryable" if retry else "error",
                        "error_category": category,
                        "http_status": getattr(error, "status_code", None),
                        "latency_ms": (perf_counter() - started) * 1000,
                    }
                )
                if retry:
                    continue
                return

            self.journal.record(
                {
                    **attempt_event,
                    "status": "ok",
                    "reported_model": result.model,
                    "answers": {
                        name: normalize_answer(value) for name, value in result.answers.items()
                    },
                    "input_tokens": result.usage.input_tokens if result.usage else None,
                    "output_tokens": result.usage.output_tokens if result.usage else None,
                    "latency_ms": result.latency_ms,
                }
            )
            return

    def group(self, group: Group) -> None:
        if group.id in self.journal.groups:
            return
        resumed = any(job.id in self.journal.requests for job in group.jobs)
        started = perf_counter()
        if group.mode == "parallel":
            with ThreadPoolExecutor(max_workers=self.profile.max_concurrency) as executor:
                list(executor.map(self.call, group.jobs))
        else:
            for job in group.jobs:
                self.call(job)
        rows = [self.journal.requests[job.id] for job in group.jobs]
        self.journal.record(
            {
                "event": "group",
                "experiment_id": "EXP-006",
                "run_id": self.run_id,
                "case_id": group.case_id,
                "group_id": group.id,
                "round": group.round,
                "position": group.position,
                "mode": group.mode,
                "status": "ok" if all(row["status"] == "ok" for row in rows) else "incomplete",
                "planned_calls": len(rows),
                "attempt_count": sum(row["attempt_count"] for row in rows),
                "latency_ms": None if resumed else (perf_counter() - started) * 1000,
            }
        )

    def execute(self, plan: Plan) -> dict:
        for job in plan.common_jobs:
            self.call(job)
        for group in plan.groups:
            self.group(group)
        return {
            "run_id": self.run_id,
            "status_counts": dict(Counter(row["status"] for row in self.journal.requests.values())),
            "attempted_requests": self.journal.attempts,
        }
