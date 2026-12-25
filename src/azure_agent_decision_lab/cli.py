"""Run a synthetic decision example against a configured deployment."""

import argparse
import logging
import sys
from pathlib import Path

from pydantic import ValidationError

from .config import AzureDecisionSettings
from .errors import DecisionProviderError
from .examples import EXAMPLES, example_request
from .providers.microsoft import MicrosoftDecisionProvider


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", choices=EXAMPLES)
    parser.add_argument("--image", type=Path, help="PNG or JPEG file for the image example")
    args = parser.parse_args(argv)
    if (args.example == "image") != (args.image is not None):
        parser.error("Use --image FILE with the image example.")

    try:
        settings = AzureDecisionSettings()
    except ValidationError as error:
        issues = ", ".join(
            ".".join(map(str, item["loc"])) or "authentication settings"
            for item in error.errors(include_input=False, include_context=False, include_url=False)
        )
        print(f"Invalid Azure configuration ({issues}). See .env.example.", file=sys.stderr)
        return 2

    try:
        request = example_request(args.example, args.image)
    except OSError:
        print("Could not read the image file.", file=sys.stderr)
        return 2
    except ValueError:
        print("Supply a nonempty PNG or JPEG file.", file=sys.stderr)
        return 2

    # The CLI emits only application telemetry, even if an SDK logs request details.
    handler = logging.StreamHandler()
    handler.addFilter(logging.Filter("azure_agent_decision_lab"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])

    try:
        with MicrosoftDecisionProvider(settings) as provider:
            result = provider.decide(request)
    except DecisionProviderError as error:
        print(error, file=sys.stderr)
        return 1

    print(result.model_dump_json(indent=2, exclude_none=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
