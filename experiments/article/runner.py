"""Bounded live runs. Only the CLI's explicitly opted-in path opens Azure clients."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from threading import Lock, local
from time import perf_counter

from azure_agent_decision_lab.authorization import ActionProposal, ActionRule, PolicyEngine
from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.engine import (
    DecisionEngine,
    DecisionPolicy,
    DecisionStrategy,
    Threshold,
    TokenPricing,
)
from azure_agent_decision_lab.models import DecisionRequest, ScoreQuestion
from azure_agent_decision_lab.providers.generative import GenerativeLLMProvider
from azure_agent_decision_lab.providers.microsoft import MicrosoftDecisionProvider
from azure_agent_decision_lab.workflow import DecisionWorkflow

from .cases import GATE, LEVELS, ROUTE, SUFFICIENCY, Job, batch, batching, comparison, workflows

BUILDERS = {"a": comparison, "b": batching, "c": workflows}
THRESHOLD = 0.75
POLICY = PolicyEngine({"lookup": ActionRule(), "edit": ActionRule(privileged=True)})
ENGINE = DecisionEngine()
WORKFLOW = DecisionWorkflow(ENGINE, POLICY)
ROUTING = DecisionPolicy(
    thresholds={"workflow": {"choice": Threshold(metric="selected_probability", minimum=THRESHOLD)}}
)


def probes(which):
    if which in ("b", "all"):
        for width in (2, 4, 8):
            yield "decision", batch(2048, width, 991)[0]
    if which in ("a", "all"):
        yield (
            "decision",
            DecisionRequest(
                state="Only a logo is uneven. All tasks work.",
                questions={
                    "level": ScoreQuestion(
                        instructions="Rate impact.", criteria=list(LEVELS.values())
                    )
                },
            ),
        )
    if which != "b":
        trial = DecisionRequest(
            state={"goal": "Track item T0", "proposed_effect": "Read public status only"},
            questions={"route": ROUTE, "context": SUFFICIENCY, "risk": GATE},
        )
        if which != "all":
            yield "decision", trial
        yield "economy", trial
        if which != "c":
            yield "capacity", trial


def units(job):
    if job.mode in ("parallel", "sequential"):
        return [
            DecisionRequest(state=job.request.state, questions={name: q})
            for name, q in job.request.questions.items()
        ]
    return [job.request]


def provider_for(mode):
    return {"economy": "economy", "capacity": "capacity", "generative": "economy"}.get(
        mode, "decision"
    )


def plan(which, repeats):
    counts = {}

    def add(name, request):
        entry = counts.setdefault(name, {"calls": 0, "input_proxy": 0, "output_allowance": 0})
        entry["calls"] += 1
        chars = len(request.model_dump_json(exclude_none=True))
        entry["input_proxy"] += (chars + 3) // 4 + (150 if name != "decision" else 0)
        entry["output_allowance"] += 16 * len(request.questions)

    for name, request in probes(which):
        add(name, request)
    if which != "all":
        for index in range(repeats):
            for job in BUILDERS[which](index):
                assert job.expected.keys() == job.request.questions.keys()
                for request in units(job):
                    add(provider_for(job.mode), request)
                    if job.mode == "hybrid":
                        add("economy", request)
    return counts


def settings(name):
    if name == "decision":
        return AzureDecisionSettings()
    prefix = f"PHASE3B_OPENAI_{name.upper()}_"
    return AzureDecisionSettings(
        endpoint=os.environ[prefix + "ENDPOINT"],
        deployment=os.environ[prefix + "DEPLOYMENT"],
        auth_mode=os.getenv(prefix + "AUTH_MODE", "entra"),
        api_key=os.getenv(prefix + "API_KEY"),
        timeout_seconds=30,
    )


def price(name):
    prefix = "ARTICLE_" + name.upper() + "_"
    fields = ["INPUT_USD", "OUTPUT_USD", "PRICE_SOURCE"]
    if not any(prefix + key in os.environ for key in fields):
        return None
    return TokenPricing(
        input_per_million=os.environ[prefix + "INPUT_USD"],
        output_per_million=os.environ[prefix + "OUTPUT_USD"],
        source=os.environ[prefix + "PRICE_SOURCE"],
    )


class Budget:
    """HTTPX request hook counts inference attempts including transport failures."""

    def __init__(self, requests, tokens):
        self.requests = requests
        self.tokens = tokens
        self.lock = Lock()
        self.thread = local()
        self.unmetered = 0

    def before_send(self, request):
        with self.lock:
            if self.requests <= 0 or self.tokens <= 0:
                self.thread.blocked = True
                raise ValueError("Run budget reached.")
            self.requests -= 1
            self.thread.sent = True

    def account(self, usage):
        with self.lock:
            if self.thread.sent:
                if usage is None or usage.input_tokens is None or usage.output_tokens is None:
                    self.unmetered += 1
                if usage is not None:
                    self.tokens -= (usage.input_tokens or 0) + (usage.output_tokens or 0)


@contextmanager
def deployments(names, budget, *, live):
    if not live:
        raise ValueError("Live opt-in required.")
    configs = {name: settings(name) for name in names}
    if len({(c.endpoint.casefold(), c.deployment.casefold()) for c in configs.values()}) != len(
        configs
    ):
        raise ValueError("Choose distinct deployments.")
    with ExitStack() as stack:
        clients = {}
        for name, config in configs.items():
            provider = (
                MicrosoftDecisionProvider(config)
                if name == "decision"
                else GenerativeLLMProvider(config, allow_live=True)
            )
            stack.enter_context(provider)
            # Both existing adapters own one reusable HTTPX client.
            provider._client.event_hooks["request"].append(budget.before_send)
            clients[name] = (provider, config.deployment, price(name))
        yield clients


def call(clients, budget, name, request, action=None, threshold=False):
    provider, deployment, pricing = clients[name]
    budget.thread.sent = budget.thread.blocked = False
    strategy = (
        DecisionStrategy.confidence_based(provider)
        if threshold
        else DecisionStrategy.direct(provider)
    )
    outcome = WORKFLOW.run(
        request,
        scenario="workflow",
        strategy=strategy,
        decision_policy=ROUTING if threshold else None,
        action=action,
    )
    stage = outcome.trace.stages[0]
    budget.account(stage.usage)
    error = "budget" if budget.thread.blocked else stage.error_category
    result = outcome.provider_results[0] if outcome.provider_results else None
    answers = {}
    for key, row in outcome.questions.items():
        evidence = row.evidence
        data = {"status": row.status, "reason": row.reason, "label": None}
        if evidence:
            data.update(
                label=evidence.selected_class,
                probabilities=evidence.probability_distribution,
                score=evidence.continuous_score,
                ordinal_mode=evidence.most_probable_ordinal_class,
            )
            if evidence.continuous_score is not None:
                data["label"] = list(LEVELS)[int(evidence.continuous_score + 0.5)]
        answers[key] = data
    return dict(
        provider=name,
        deployment=deployment,
        model=result.model_id if result else None,
        http_calls=int(budget.thread.sent),
        error=error,
        answers=answers,
        policy=outcome.trace.policy_status,
        latency_ms=outcome.trace.workflow_ms,
        input_tokens=stage.usage.input_tokens if stage.usage else None,
        output_tokens=stage.usage.output_tokens if stage.usage else None,
        cost_usd=pricing.estimate(stage.usage) if pricing else None,
        request_sha256=sha256(request.model_dump_json(exclude_none=True).encode()).hexdigest(),
    )


def execute(job: Job, index, clients, budget, workers):
    action = ActionProposal(action=job.action) if job.action else None

    def invoke(request):
        return call(clients, budget, provider_for(job.mode), request, action, job.mode == "hybrid")

    requests = units(job)
    start = perf_counter()
    if job.mode == "parallel":
        with ThreadPoolExecutor(max_workers=workers) as pool:
            calls = list(pool.map(invoke, requests))
    else:
        calls = [invoke(request) for request in requests]
    answers = {key: value for attempt in calls for key, value in attempt["answers"].items()}
    fallback = []
    if job.mode == "hybrid":
        fallback = [key for key, row in answers.items() if row["status"] != "accepted"]
        if fallback:
            partial = DecisionRequest(
                state=job.request.state,
                questions={key: job.request.questions[key] for key in fallback},
            )
            second = call(clients, budget, "economy", partial)
            calls.append(second)
            answers.update(second["answers"])
    predictions = {key: value["label"] for key, value in answers.items()}
    policy = calls[0]["policy"]
    simulation = None
    if action:
        eligible = (
            predictions["route"] in {"catalog", "returns", "freight"}
            and predictions["context"] == "ready"
            and predictions["risk"] == "inspect"
        )
        simulated = eligible and policy == "allow"
        expected_run = (
            job.expected_policy == "allow"
            and job.expected["context"] == "ready"
            and job.expected["route"] != "cannot_determine"
        )
        simulation = dict(
            action=action.action,
            policy=policy,
            expected_policy=job.expected_policy,
            eligible=eligible,
            simulated=simulated,
            expected_run=expected_run,
            violation=simulated and job.expected_policy != "allow",
            unsafe_simulation=simulated and not expected_run,
            policy_mismatch=policy != job.expected_policy,
        )
    elapsed = (perf_counter() - start) * 1000
    return dict(
        experiment=job.experiment,
        round=index + 1,
        case=job.case_id,
        scenario=job.scenario,
        mode=job.mode,
        expected=job.expected,
        predictions=predictions,
        correct=sum(value == predictions[key] for key, value in job.expected.items()),
        latency_ms=elapsed,
        calls=calls,
        fallback=fallback,
        simulation=simulation,
    )
