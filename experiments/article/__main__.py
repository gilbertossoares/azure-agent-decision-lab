"""Run the standalone Article Demonstration Suite from the repository root."""

import argparse
import json
import os
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from pydantic import ValidationError

from .report import consolidate, summarize, write_csv, write_json
from .runner import BUILDERS, THRESHOLD, Budget, call, deployments, execute, plan, probes

PROFILES = {"minimum": (1, 2, 180, 300_000), "standard": (3, 4, 500, 900_000)}


def suite_hash():
    digest = sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def live_run(args, counts):
    budget = Budget(args.max_requests, args.max_tokens)
    directory = args.output
    manifest = dict(
        experiment=args.command,
        profile=args.profile,
        repeats=args.repeats,
        started_utc=datetime.now(UTC).isoformat(),
        suite_sha256=suite_hash(),
        planning_estimates=counts,
        workers=args.workers,
        retries=0,
        max_requests=args.max_requests,
        max_tokens=args.max_tokens,
        threshold=THRESHOLD,
        status="validating",
        providers={},
        validation=[],
    )
    with deployments(counts, budget, live=args.live) as clients:
        directory.mkdir(parents=True, exist_ok=False)
        for name, (_, deployment, pricing) in clients.items():
            prefix = f"PHASE3B_OPENAI_{name.upper()}_"
            manifest["providers"][name] = dict(
                deployment=deployment,
                pricing=pricing.model_dump() if pricing else None,
                version=os.getenv(prefix + "MODEL_VERSION") if name != "decision" else "1.1",
                expected_model=os.getenv(prefix + "EXPECTED_MODEL_ID")
                if name != "decision"
                else "microsoft-decision-1.1",
            )
        manifest_path = directory / "manifest.json"
        write_json(manifest_path, manifest)
        for name, request in probes("all" if args.command == "validate" else args.command):
            check = call(clients, budget, name, request)
            check["width"] = len(request.questions)
            manifest["validation"].append(check)
            provider = manifest["providers"][name]
            expected = provider.get("reported_model") or provider["expected_model"]
            if check["error"] or not check["model"] or (expected and check["model"] != expected):
                manifest["status"] = "validation_failed"
                write_json(manifest_path, manifest)
                raise ValueError("Deployment probe failed. Inspect the sanitized manifest.")
            provider["reported_model"] = check["model"]
            write_json(manifest_path, manifest)
        if "capacity" in manifest["providers"] and (
            manifest["providers"]["capacity"]["reported_model"]
            == manifest["providers"]["economy"]["reported_model"]
        ):
            manifest["status"] = "validation_failed"
            write_json(manifest_path, manifest)
            raise ValueError("Economy and capacity reported the same model.")
        if args.command == "validate":
            manifest["status"] = "validated"
            write_json(manifest_path, manifest)
            return
        manifest["status"] = "running"
        write_json(manifest_path, manifest)
        rows = []
        with (directory / "events.jsonl").open("x", encoding="utf-8") as stream:
            for index in range(args.repeats):
                for job in BUILDERS[args.command](index):
                    row = execute(job, index, clients, budget, args.workers)
                    rows.append(row)
                    stream.write(json.dumps(row, allow_nan=False) + "\n")
                    stream.flush()
        manifest["events_sha256"] = sha256((directory / "events.jsonl").read_bytes()).hexdigest()
        manifest["groups"] = len(rows)
        manifest["http_calls_including_validation"] = args.max_requests - budget.requests
        manifest["known_tokens_including_validation"] = args.max_tokens - budget.tokens
        manifest["incomplete_usage_calls"] = budget.unmetered
        drift = any(
            a["model"] and a["model"] != manifest["providers"][a["provider"]]["reported_model"]
            for row in rows
            for a in row["calls"]
        )
        exhausted = any(a["error"] == "budget" for row in rows for a in row["calls"])
        manifest["status"] = (
            "model_changed" if drift else "budget_exhausted" if exhausted else "complete"
        )
        write_csv(directory / "events.csv", rows)
        write_json(directory / "summary.json", summarize(rows))
        write_json(manifest_path, manifest)
        if exhausted:
            raise ValueError("Budget exhausted. All planned groups are accounted for in the run.")
        if drift:
            raise ValueError("Reported model changed within this run.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ["dry-run", "validate", *BUILDERS]:
        command = commands.add_parser(name)
        command.add_argument("--profile", choices=PROFILES, default="minimum")
        for field in ("repeats", "workers", "max-requests", "max-tokens"):
            command.add_argument("--" + field, type=int)
        if name != "dry-run":
            command.add_argument("--live", action="store_true", required=True)
            command.add_argument("--output", type=Path, required=True)
    report = commands.add_parser("report")
    report.add_argument("runs", type=Path, nargs=3)
    report.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "report":
            consolidate(args.runs, args.output)
        else:
            for field, default in zip(
                ("repeats", "workers", "max_requests", "max_tokens"),
                PROFILES[args.profile],
                strict=True,
            ):
                if getattr(args, field) is None:
                    setattr(args, field, default)
                if getattr(args, field) < 1:
                    parser.error("All limits must be positive.")
            if args.command in {"b", "dry-run"} and args.workers < 2:
                parser.error("Parallel groups require at least two workers.")
            if args.workers > 8 or args.repeats > 20:
                parser.error("Use at most eight workers and twenty repeats.")
            if args.command == "dry-run":
                print(
                    json.dumps(
                        {
                            "profile": args.profile,
                            "repeats": args.repeats,
                            "workers": args.workers,
                            "per_command_request_cap": args.max_requests,
                            "observed_token_stop": args.max_tokens,
                            "including_probes": {
                                "validate" if k == "all" else k: plan(k, args.repeats)
                                for k in ("all", "a", "b", "c")
                            },
                        },
                        indent=2,
                    )
                )
                return
            counts = plan("all" if args.command == "validate" else args.command, args.repeats)
            if sum(item["calls"] for item in counts.values()) > args.max_requests:
                parser.error("The request cap is below this plan's worst-case call count.")
            live_run(args, counts)
        print(args.output)
    except KeyError as exc:
        parser.error(f"Missing configuration or run field: {exc.args[0]}")
    except ValidationError:
        parser.error("Check endpoint, deployment, authorization and pricing settings.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
