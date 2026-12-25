"""Build a deterministic, offline plan for the Phase 1B protocol."""

import itertools
import json
import random
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, HttpUrl

from azure_agent_decision_lab.models import ChoiceQuestion, DecisionRequest, ImageAsset

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "configs" / "minimum.json"
DEFAULT_OUTPUT = ROOT.parent / "results"
EXPERIMENTS = tuple(f"EXP-{number:03d}" for number in range(1, 7))
Mode = Literal["sequential", "parallel", "batch"]
PositiveInt = Annotated[int, Field(ge=1)]


class Pricing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Literal["USD"]
    basis: Annotated[str, Field(min_length=1)]
    source: HttpUrl
    input_per_million: Annotated[FiniteFloat, Field(ge=0)]
    output_per_million: Annotated[FiniteFloat, Field(ge=0)]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: int
    repeat_count: Annotated[int, Field(ge=2)]
    permutation_count: Annotated[int, Field(ge=1, le=5)]
    batch_rounds: Annotated[int, Field(ge=3, multiple_of=3)]
    abstention_threshold: Annotated[FiniteFloat, Field(ge=0, le=1)]
    max_requests: PositiveInt
    max_attempts: PositiveInt
    retry_backoff_seconds: Annotated[FiniteFloat, Field(gt=0, le=60)]
    max_concurrency: PositiveInt
    pricing: Pricing | None = None


@dataclass(frozen=True)
class Job:
    id: str
    experiment_id: str
    case_id: str
    domain: str
    stratum: str | None
    variant: str
    request: DecisionRequest
    group_id: str | None = None
    round: int | None = None

    @property
    def request_hash(self) -> str:
        return digest(self.request.model_dump_json(exclude_none=True).encode())


@dataclass(frozen=True)
class Group:
    id: str
    case_id: str
    round: int
    position: int
    mode: Mode
    jobs: tuple[Job, ...]


@dataclass(frozen=True)
class Plan:
    common_jobs: tuple[Job, ...]
    groups: tuple[Group, ...]

    @property
    def jobs(self) -> tuple[Job, ...]:
        return self.common_jobs + tuple(job for group in self.groups for job in group.jobs)

    def counts(self) -> dict[str, int]:
        return {exp: sum(job.experiment_id == exp for job in self.jobs) for exp in EXPERIMENTS}


def digest(content: bytes) -> str:
    return sha256(content).hexdigest()


def permuted_criteria(criteria: dict[str, str], count: int, seed: int) -> list[dict[str, str]]:
    base = tuple(criteria)
    choices = [order for order in itertools.permutations(base) if order != base]
    if count > len(choices):
        raise ValueError("Permutation count exceeds the available distinct option orders.")
    return [
        {key: criteria[key] for key in order}
        for order in random.Random(seed).sample(choices, count)
    ]


def build_plan(profile: Profile, experiments: tuple[str, ...] = EXPERIMENTS) -> Plan:
    cases_path = ROOT / "cases" / "synthetic.jsonl"
    cases = {
        row["id"]: row
        for line in cases_path.read_text(encoding="utf-8").splitlines()
        if (row := json.loads(line))
    }
    common: list[Job] = []
    groups: list[Group] = []
    clear = cases["routing-clear"]
    routing = ChoiceQuestion.model_validate(clear["questions"]["route"])
    context = cases["context-ready"]

    def make_job(
        exp: str,
        case: dict,
        variant: str,
        request: DecisionRequest | None = None,
        *,
        group_id: str | None = None,
        round_number: int | None = None,
    ) -> Job:
        return Job(
            id=f"{exp}/{case['id']}/{variant}" if group_id is None else f"{group_id}/{variant}",
            experiment_id=exp,
            case_id=case["id"],
            domain=case["domain"],
            stratum=case.get("stratum"),
            variant=variant,
            request=request
            if request is not None
            else DecisionRequest(state=case["state"], questions=case["questions"]),
            group_id=group_id,
            round=round_number,
        )

    if "EXP-001" in experiments:
        for case_id, variant in (
            ("gate-readonly", "noul"),
            ("routing-clear", "choice"),
            ("incident-outage", "score"),
            ("context-ready", "mixed_batch"),
        ):
            common.append(make_job("EXP-001", cases[case_id], variant))
        image = cases["incident-status-image"]
        for fmt, path in (
            ("png", ROOT.parents[1] / "examples" / "red-square.png"),
            ("jpeg", cases_path.parent / "red-square.jpg"),
        ):
            asset = ImageAsset.from_bytes(path.read_bytes(), format=fmt)
            for syntax, key, reference in (
                ("learn", f"marker.{fmt}", f"image:marker.{fmt}"),
                ("blog", "[marker]", "[marker]"),
            ):
                request = DecisionRequest(
                    state=f"{image['state']} {reference}",
                    questions=image["questions"],
                    assets={key: asset},
                )
                common.append(make_job("EXP-001", image, f"{fmt}_{syntax}", request))

    if "EXP-002" in experiments:
        for trial in range(1, profile.repeat_count + 1):
            common.append(make_job("EXP-002", clear, f"repeat_{trial:04}", round_number=trial))

    def route_request(case: dict, question: ChoiceQuestion) -> DecisionRequest:
        return DecisionRequest(state=case["state"], questions={"route": question})

    if "EXP-003" in experiments:
        orders = [
            routing.criteria,
            *permuted_criteria(routing.criteria, profile.permutation_count, profile.seed),
        ]
        for index, order in enumerate(orders):
            variant = "original" if index == 0 else f"permutation_{index:02}"
            question = routing.model_copy(update={"criteria": order})
            common.append(make_job("EXP-003", clear, variant, route_request(clear, question)))

    if "EXP-004" in experiments:
        for variant, text in {"en-US-1": routing.instructions, **clear["wordings"]}.items():
            question = routing.model_copy(update={"instructions": text})
            common.append(make_job("EXP-004", clear, variant, route_request(clear, question)))

    if "EXP-005" in experiments:
        explicit = routing.model_copy(
            update={
                "criteria": {
                    **routing.criteria,
                    "cannot_determine": (
                        "No listed agent clearly fits, the report is ambiguous, "
                        "or there is insufficient information to select one."
                    ),
                }
            }
        )
        for case in cases.values():
            if case["domain"] == "agent_routing":
                for variant, question in (("forced", routing), ("explicit", explicit)):
                    common.append(make_job("EXP-005", case, variant, route_request(case, question)))

    if "EXP-006" in experiments:
        if profile.max_concurrency < 2:
            raise ValueError("EXP-006 requires max_concurrency of at least 2.")
        modes: list[Mode] = ["sequential", "parallel", "batch"]
        random.Random(profile.seed).shuffle(modes)
        for round_number in range(1, profile.batch_rounds + 1):
            offset = (round_number - 1) % len(modes)
            for position, mode in enumerate(modes[offset:] + modes[:offset], start=1):
                group_id = f"EXP-006/{context['id']}/{round_number:04}/{mode}"
                questions = context["questions"]
                variants = (
                    (("all", questions),)
                    if mode == "batch"
                    else ((name, {name: question}) for name, question in questions.items())
                )
                jobs = tuple(
                    make_job(
                        "EXP-006",
                        context,
                        name,
                        DecisionRequest(state=context["state"], questions=selected),
                        group_id=group_id,
                        round_number=round_number,
                    )
                    for name, selected in variants
                )
                groups.append(Group(group_id, context["id"], round_number, position, mode, jobs))

    return Plan(tuple(common), tuple(groups))


def plan_details(plan: Plan, profile: Profile) -> dict:
    worst_case = len(plan.jobs) * profile.max_attempts
    if worst_case > profile.max_requests:
        raise ValueError(
            f"The plan reserves {worst_case} attempts including retries, "
            f"above max_requests={profile.max_requests}."
        )
    return {
        "experiment_requests": plan.counts(),
        "case_count": len({job.case_id for job in plan.jobs}),
        "planned_requests": len(plan.jobs),
        "maximum_planned_attempts": worst_case,
        "max_requests": profile.max_requests,
        "max_concurrency": profile.max_concurrency,
        "estimated_cost_usd": None,
    }
