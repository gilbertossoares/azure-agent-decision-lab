"""Phase 2 decision workflows. Examples use offline fixtures by default."""

import argparse
import json
import sys
from contextlib import ExitStack
from pathlib import Path
from pickle import UnpicklingError

import httpx

from .authorization import ActionProposal, ActionRule, PolicyEngine
from .config import AzureDecisionSettings
from .engine import DecisionEngine, DecisionPolicy, DecisionStrategy, Threshold
from .models import ChoiceQuestion, DecisionRequest, NoulQuestion, ScoreQuestion
from .providers.classical import ClassicalMLProvider, TrainingSpec
from .providers.generative import GenerativeLLMProvider
from .providers.microsoft import MicrosoftDecisionProvider
from .providers.rules import ClassificationRule, DeterministicRuleProvider, RuleCondition, RuleSet
from .workflow import DecisionWorkflow

_DEMOS = (
    "rules",
    "microsoft",
    "classical",
    "abstention",
    "threshold",
    "cascade",
    "policy-denial",
    "batch",
    "rule-first",
    "generative",
)
_LIVE_DEMOS = {"microsoft", "batch", "generative"}


def _request(name: str) -> DecisionRequest:
    options = {"billing": "Invoices and duplicate charges", "technical": "Software errors"}
    if name == "abstention":
        options["cannot_determine"] = "The state does not support a routing decision."
    questions = {
        "route": ChoiceQuestion(
            instructions="Which team should review this synthetic report?", criteria=options
        )
    }
    if name == "batch":
        questions.update(
            {
                "has_context": NoulQuestion(instructions="Can the team start its review?"),
                "impact": ScoreQuestion(
                    instructions="What is the impact?",
                    criteria=["Cosmetic issue", "One operation affected", "Service unavailable"],
                ),
            }
        )
    return DecisionRequest(
        state={"message": "The Atlas simulator issued a duplicate charge for invoice DEMO-1."},
        questions=questions,
    )


def _rules() -> DeterministicRuleProvider:
    return DeterministicRuleProvider(
        RuleSet(
            version="demo-rules-v1",
            rules=(
                ClassificationRule(
                    id="invoice-mention",
                    question="route",
                    selected_class="billing",
                    conditions=(
                        RuleCondition(path=("message",), operator="contains", value="invoice"),
                    ),
                ),
            ),
        )
    )


def _demo_classifier() -> ClassicalMLProvider:
    # Smoke-test fixture only. The train command accepts a caller's separate training data.
    spec = TrainingSpec.model_validate(
        {
            "version": "demo-ml-fixture",
            "tasks": {
                "route": {
                    "question_type": "choice",
                    "examples": [
                        {"state": "Duplicate invoice payment charge", "label": "billing"},
                        {"state": "Invoice charges and refund", "label": "billing"},
                        {"state": "Software error crashes service", "label": "technical"},
                        {"state": "Software app outage and error", "label": "technical"},
                    ],
                }
            },
        }
    )
    return ClassicalMLProvider.train(spec)


def _mock_settings() -> AzureDecisionSettings:
    return AzureDecisionSettings(
        endpoint="https://decision-lab.example.test",
        deployment="simulated",
        auth_mode="api_key",
        api_key="fixture-key",
        timeout_seconds=5,
    )


def _system_one_fixture(request: httpx.Request) -> httpx.Response:
    questions = json.loads(request.content)["questions"]
    answers = {}
    for name, question in questions.items():
        match question["type"]:
            case "choice":
                options = question["criteria"]
                chosen = "cannot_determine" if "cannot_determine" in options else "billing"
                answers[name] = {
                    "type": "choice",
                    "choice": chosen,
                    "confidence": 0.77,
                    "probabilities": {
                        label: 0.96 if label == chosen else 0.04 / (len(options) - 1)
                        for label in options
                    },
                }
            case "noul":
                answers[name] = {"type": "noul", "noul": 0.82}
            case "score":
                answers[name] = {
                    "type": "score",
                    "score": 1.6,
                    "probabilities": {"0": 0.1, "1": 0.2, "2": 0.7},
                }
    return httpx.Response(200, json={"model": "simulated-decision", "answers": answers})


def _generative_fixture(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/openai/v1/chat/completions"
    return httpx.Response(
        200,
        json={
            "model": "simulated-generative",
            "choices": [{"finish_reason": "stop", "message": {"content": '{"route":"billing"}'}}],
        },
    )


def _preview_route() -> dict[str, str]:
    return {"name": "preview_route", "status": "simulated"}


def _run(args: argparse.Namespace) -> int:
    name = args.example
    request = _request(name)
    decision_policy = DecisionPolicy(
        thresholds={"routing": {"choice": Threshold(metric="selected_probability", minimum=0.85)}}
    )
    with ExitStack() as stack:
        if name == "rules":
            strategy = DecisionStrategy.direct(_rules())
        elif name == "classical":
            classifier = (
                ClassicalMLProvider.load(args.artifact, trusted=args.trust_local_artifact)
                if args.artifact is not None
                else _demo_classifier()
            )
            strategy = DecisionStrategy.direct(classifier)
        elif name == "generative":
            settings = AzureDecisionSettings() if args.live else _mock_settings()
            client = stack.enter_context(
                GenerativeLLMProvider(
                    settings,
                    allow_live=args.live,
                    structured_outputs=not args.json_mode,
                    transport=None if args.live else httpx.MockTransport(_generative_fixture),
                )
            )
            strategy = DecisionStrategy.direct(client)
        else:
            settings = AzureDecisionSettings() if args.live else _mock_settings()
            client = stack.enter_context(
                MicrosoftDecisionProvider(
                    settings,
                    transport=None if args.live else httpx.MockTransport(_system_one_fixture),
                )
            )
            match name:
                case "abstention":
                    strategy = DecisionStrategy.explicit_abstention(client)
                case "threshold":
                    strategy = DecisionStrategy.confidence_based(client)
                case "cascade":
                    strategy = DecisionStrategy.cascade(_rules(), client, max_depth=2)
                case "rule-first":
                    strategy = DecisionStrategy.rule_first(_rules(), client)
                case _:
                    strategy = DecisionStrategy.direct(client)

        policy = PolicyEngine({"preview_route": ActionRule(required_parameters={"ticket_id"})})
        action = ActionProposal(
            action="export_records" if name == "policy-denial" else "preview_route",
            parameters={"ticket_id": "DEMO-1"},
        )
        outcome = DecisionWorkflow(DecisionEngine(), policy).run(
            request,
            scenario="routing",
            strategy=strategy,
            decision_policy=decision_policy,
            action=action,
        )
    tool = (
        _preview_route()
        if outcome.status == "accepted" and outcome.trace.policy_status == "allow"
        else None
    )
    print(
        json.dumps(
            {
                "mode": "live" if args.live else "simulated",
                "decision": outcome.model_dump(mode="json", exclude_none=True),
                "simulated_tool": tool,
            },
            indent=2,
        )
    )
    return 1 if outcome.status == "failed" else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", choices=(*_DEMOS, "train"))
    parser.add_argument("--live", action="store_true", help="Opt in to Azure inference.")
    parser.add_argument("--json-mode", action="store_true", help="Use JSON mode for the LLM.")
    parser.add_argument("--training-data", type=Path, help="Training specification JSON for train.")
    parser.add_argument("--artifact", type=Path, help="Local model path for train or classical.")
    parser.add_argument("--trust-local-artifact", action="store_true", help="Trust the model file.")
    args = parser.parse_args(argv)
    if args.live and args.example not in _LIVE_DEMOS:
        parser.error("--live is available for microsoft, batch, and generative.")
    if args.json_mode and args.example != "generative":
        parser.error("--json-mode applies to the generative example.")
    if args.example == "train":
        if args.training_data is None or args.artifact is None:
            parser.error("train requires --training-data and --artifact.")
        try:
            ClassicalMLProvider.train(
                TrainingSpec.model_validate_json(args.training_data.read_bytes())
            ).save(args.artifact)
        except (OSError, ValueError):
            print(
                "Could not train or save the model. Verify the training schema and path.",
                file=sys.stderr,
            )
            return 2
        print("Trained and saved the local artifact.")
        return 0
    if args.training_data is not None or (
        args.artifact is not None and args.example != "classical"
    ):
        parser.error("Training inputs apply to train, and classical accepts an artifact.")
    if args.artifact is not None and not args.trust_local_artifact:
        parser.error("--artifact for classical requires --trust-local-artifact.")
    try:
        return _run(args)
    except (OSError, ValueError, EOFError, UnpicklingError):
        print(
            "Could not configure the example. Check Azure settings or the artifact.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
