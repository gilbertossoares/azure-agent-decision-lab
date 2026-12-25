"""Deterministic authorization for actions proposed by a calling workflow."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from .models import NonEmptyText

PolicyStatus = Literal["allow", "deny", "require_approval"]


class ActionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    action: NonEmptyText
    parameters: dict[str, JsonValue] = Field(default_factory=dict, repr=False)


class ActionRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    required_parameters: frozenset[str] = frozenset()
    privileged: bool = False


class PolicyVerdict(BaseModel):
    status: PolicyStatus
    reason: Literal[
        "action_outside_allowlist",
        "required_parameter_missing",
        "privileged_operation",
        "authorization_criteria_met",
    ]


class PolicyEngine:
    def __init__(self, allowlist: dict[str, ActionRule]) -> None:
        self._allowlist = dict(allowlist)

    def authorize(
        self,
        proposal: ActionProposal,
        *,
        verified_approval: bool = False,
    ) -> PolicyVerdict:
        rule = self._allowlist.get(proposal.action)
        if rule is None:
            return PolicyVerdict(status="deny", reason="action_outside_allowlist")

        for name in rule.required_parameters:
            value = proposal.parameters.get(name)
            if value is None or (isinstance(value, str) and not value.strip()):
                return PolicyVerdict(status="deny", reason="required_parameter_missing")
        if rule.privileged and verified_approval is not True:
            return PolicyVerdict(status="require_approval", reason="privileged_operation")
        return PolicyVerdict(status="allow", reason="authorization_criteria_met")
