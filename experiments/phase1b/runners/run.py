"""Plan or explicitly run Phase 1B against a configured Microsoft Foundry deployment."""

import argparse
import json
import platform
import re
import sys
from importlib.metadata import version
from pathlib import Path

from pydantic import ValidationError

from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.models import ChoiceQuestion
from azure_agent_decision_lab.providers.microsoft import MicrosoftDecisionProvider

from ..plan import (
    DEFAULT_CONFIG,
    DEFAULT_OUTPUT,
    EXPERIMENTS,
    ROOT,
    Profile,
    build_plan,
    digest,
    plan_details,
)
from .execution import Execution
from .journal import Journal, atomic_json, locked_run, utc_now


def _protocol_hash() -> str:
    root = ROOT.parents[1]
    paths = [*ROOT.rglob("*.py"), *(root / "src" / "azure_agent_decision_lab").rglob("*.py")]
    return digest(b"".join(path.read_bytes() for path in sorted(paths)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Plan locally (default).")
    mode.add_argument("--live", action="store_true", help="Opt in to Azure inference requests.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--experiment", choices=EXPERIMENTS, action="append")
    parser.add_argument("--run-id", help="Required for live runs.")
    parser.add_argument("--resume", action="store_true", help="Continue the named live run.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    if args.resume and not args.live:
        parser.error("--resume requires --live.")
    if args.live and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.run_id or ""):
        parser.error(
            "--live requires --run-id using up to 80 letters, digits, underscores or dashes."
        )

    try:
        profile = Profile.model_validate_json(args.config.read_bytes())
        experiments = tuple(args.experiment or EXPERIMENTS)
        plan = build_plan(profile, experiments)
        details = plan_details(plan, profile)
    except ValidationError:
        print("Invalid experiment profile or case data.", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"Could not plan the run ({error}).", file=sys.stderr)
        return 2

    if not args.live:
        print(json.dumps({"mode": "dry-run", **details}, indent=2))
        return 0

    try:
        settings = AzureDecisionSettings()
    except ValidationError:
        print("Invalid Azure configuration. See .env.example.", file=sys.stderr)
        return 2

    directory = args.output_dir / args.run_id
    metadata = {
        "schema_version": 1,
        "run_id": args.run_id,
        "provider": "microsoft_foundry",
        "deployment": settings.deployment,
        "endpoint_hash": digest(settings.endpoint.encode()),
        "auth_mode": settings.auth_mode,
        "timeout_seconds": settings.timeout_seconds,
        "profile": profile.model_dump(mode="json"),
        "experiments": list(experiments),
        "entry_point": "python -m experiments.phase1b.runners.run",
        "plan": details,
        "jobs": {
            job.id: {
                "request_hash": job.request_hash,
                "option_order": {
                    name: list(question.criteria)
                    for name, question in job.request.questions.items()
                    if isinstance(question, ChoiceQuestion)
                },
            }
            for job in plan.jobs
        },
        "group_order": [group.id for group in plan.groups],
        "protocol_hash": _protocol_hash(),
        "environment": {
            "python": platform.python_version(),
            **{name: version(name) for name in ("azure-identity", "httpx", "pydantic")},
        },
    }
    try:
        if args.resume:
            if not directory.is_dir():
                raise ValueError("The run directory does not exist.")
        else:
            directory.mkdir(parents=True)
        with locked_run(directory):
            manifest = directory / "manifest.json"
            if args.resume:
                existing = json.loads(manifest.read_bytes())
                existing.pop("created_at_utc", None)
                if existing != metadata:
                    raise ValueError("The run manifest does not match the selected run inputs.")
            else:
                atomic_json(
                    manifest,
                    {
                        **metadata,
                        "created_at_utc": utc_now(),
                    },
                )

            journal = Journal(directory / "events.jsonl", max_requests=profile.max_requests)
            with MicrosoftDecisionProvider(settings) as provider:
                summary = Execution(
                    provider, journal, profile, run_id=args.run_id, deployment=settings.deployment
                ).execute(plan)
    except FileExistsError:
        print(
            "The run directory already exists. Use --resume or a different run ID.", file=sys.stderr
        )
        return 2
    except (OSError, ValueError) as error:
        print(f"Could not execute the run ({error}).", file=sys.stderr)
        return 2

    print(json.dumps(summary, indent=2))
    return 0 if summary["status_counts"] == {"ok": len(plan.jobs)} else 1


if __name__ == "__main__":
    raise SystemExit(main())
