"""Bounded standalone Microsoft Decision batch capability probe."""

import argparse
import json

from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.errors import DecisionHTTPError, DecisionProviderError
from azure_agent_decision_lab.models import DecisionRequest, NoulQuestion
from azure_agent_decision_lab.providers.microsoft import MicrosoftDecisionProvider


def probe_request(questions: int, copies: int) -> DecisionRequest:
    return DecisionRequest(
        state="The demonstration folder is blue. " * copies,
        questions={
            f"color_{index}": NoulQuestion(instructions="Is the folder blue in the demonstration?")
            for index in range(1, questions + 1)
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=int, nargs="+", required=True)
    parser.add_argument("--state-copies", type=int, default=1)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)
    if (
        not 1 <= len(args.questions) <= 4
        or args.questions != sorted(set(args.questions))
        or any(not 1 <= value <= 32 for value in args.questions)
        or not 1 <= args.state_copies <= 256
    ):
        parser.error("Use one to four ascending unique counts (1–32), and 1–256 state copies.")
    requests = [probe_request(count, args.state_copies) for count in args.questions]
    plan = [
        {
            "questions": len(request.questions),
            "request_bytes_without_deployment": len(
                request.model_dump_json(exclude_none=True).encode()
            ),
        }
        for request in requests
    ]
    if not args.live:
        print(json.dumps({"mode": "dry_run", "requests": plan}, indent=2))
        return 0
    settings = AzureDecisionSettings()
    with MicrosoftDecisionProvider(settings) as provider:
        for cell, request in zip(plan, requests, strict=True):
            try:
                result = provider.evaluate(request)
            except DecisionProviderError as exc:
                print(
                    json.dumps(
                        {
                            **cell,
                            "outcome": type(exc).__name__,
                            "http_status": exc.status_code
                            if isinstance(exc, DecisionHTTPError)
                            else None,
                        }
                    )
                )
                return 1
            print(
                json.dumps(
                    {
                        **cell,
                        "outcome": "accepted",
                        "reported_model_id": result.model_id,
                        "answers": len(result.answers),
                        "provider_ms": result.timing.provider_ms,
                        "usage": result.usage.model_dump() if result.usage else None,
                    }
                )
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
