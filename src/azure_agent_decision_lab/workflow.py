"""Compose semantic routing with an independent authorization check."""

from time import perf_counter

from .authorization import ActionProposal, PolicyEngine
from .engine import DecisionEngine, DecisionOutcome, DecisionPolicy, DecisionStrategy
from .models import DecisionRequest


class DecisionWorkflow:
    """Evaluate a decision and, independently, the caller's proposed action."""

    def __init__(self, engine: DecisionEngine, policy_engine: PolicyEngine) -> None:
        self._engine = engine
        self._policy_engine = policy_engine

    def run(
        self,
        request: DecisionRequest,
        *,
        scenario: str,
        strategy: DecisionStrategy,
        action: ActionProposal | None = None,
        decision_policy: DecisionPolicy | None = None,
        verified_approval: bool = False,
    ) -> DecisionOutcome:
        started = perf_counter()
        outcome = self._engine.decide(
            request, scenario=scenario, strategy=strategy, policy=decision_policy
        )
        if action is not None:
            policy_started = perf_counter()
            verdict = self._policy_engine.authorize(action, verified_approval=verified_approval)
            outcome.trace.policy_status = verdict.status
            outcome.trace.policy_reason = verdict.reason
            outcome.trace.policy_ms = (perf_counter() - policy_started) * 1000
        outcome.trace.workflow_ms = (perf_counter() - started) * 1000
        return outcome
