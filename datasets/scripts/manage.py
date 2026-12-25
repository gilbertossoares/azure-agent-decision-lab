"""Local dataset administration. Run as python -m datasets.scripts.manage."""

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from experiments.phase3.candidates import generate
from experiments.phase3.dataset import (
    SEED,
    append_review,
    audit_partitions,
    coverage,
    digest,
    duplicates,
    freeze,
    jsonl,
    partition,
    read_rows,
    resolve,
    split_coverage,
    validate,
    verify_release,
)
from experiments.phase3.schema import Annotation, Case, ReviewEvent

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "candidates" / "phase3-v0.1.0.jsonl"
JOURNAL = ROOT / "reviewed" / "reviews.jsonl"


def _write(path: Path, data: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(data)


def _print(value: dict | list) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in (
        "validate",
        "duplicates",
        "coverage",
        "partition",
        "audit-preview",
        "export",
        "review",
        "adjudicate",
        "review-status",
        "export-reviewed",
        "freeze",
    ):
        command = sub.add_parser(name)
        command.add_argument("--candidates", type=Path, default=CANDIDATES)
        if name in {"review", "adjudicate", "review-status", "export-reviewed", "freeze"}:
            command.add_argument("--journal", type=Path, default=JOURNAL)
        if name in {"partition", "freeze"}:
            command.add_argument("--seed", type=int, default=SEED)
            command.add_argument("--output", type=Path, required=True)
        if name == "audit-preview":
            command.add_argument("--preview", type=Path, required=True)
        if name in {"review", "adjudicate"}:
            command.add_argument("--case-id", required=True)
            command.add_argument("--reviewer", required=True)
            command.add_argument("--annotation", type=Path, required=True)
            command.add_argument("--attest-human", action="store_true", required=True)
        if name == "export-reviewed":
            command.add_argument("--output", type=Path, required=True)
        if name == "export":
            command.add_argument("--format", choices=["jsonl", "csv"], default="jsonl")
            command.add_argument("--blind", action="store_true", help="Omit proposed annotations.")
            command.add_argument("--output", type=Path, required=True)
    sub.add_parser("generate").add_argument("--output", type=Path, required=True)
    sub.add_parser("verify").add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            cases = generate()
            validate(cases, candidates_only=True)
            _write(args.output, jsonl(cases))
        elif args.command == "freeze":
            _print(freeze(args.candidates, args.journal, args.output, seed=args.seed))
        elif args.command == "verify":
            _print(verify_release(args.directory))
        else:
            _operate(args)
    except (OSError, ValueError, KeyError) as error:
        print(f"Dataset operation failed: {error}", file=sys.stderr)
        return 2
    return 0


def _operate(args: argparse.Namespace) -> None:
    cases = read_rows(args.candidates, Case)
    command = args.command
    if command == "duplicates":
        _print(duplicates(cases))
        return
    validate(cases, candidates_only=True)
    if command in {"validate", "coverage"}:
        _print(coverage(cases))
    elif command == "audit-preview":
        preview = json.loads(args.preview.read_bytes())
        if preview["status"] != "candidate_preview" or (
            preview["candidates_sha256"] != digest(args.candidates.read_bytes())
        ):
            raise ValueError("The preview does not match this candidate file.")
        by_id = {case.case_id: case for case in cases}
        parts = {
            name: [by_id[case_id] for case_id in ids]
            for name, ids in preview["assignments"].items()
        }
        audit_partitions(parts)
        if (
            sum(map(len, parts.values())) != len(cases)
            or split_coverage(parts) != preview["coverage"]
        ):
            raise ValueError("The preview membership or coverage is incomplete.")
        _print({"status": "passed", "cases": len(cases), "cross_partition_leakage": 0})
    elif command == "partition":
        parts = partition(cases, seed=args.seed)
        # Only publish case-ID assignments for candidates, with a distinct preview marker.
        _write(
            args.output,
            (
                json.dumps(
                    {
                        "status": "candidate_preview",
                        "seed": args.seed,
                        "candidates_sha256": digest(args.candidates.read_bytes()),
                        "assignments": {
                            name: [case.case_id for case in rows] for name, rows in parts.items()
                        },
                        "coverage": split_coverage(parts),
                    },
                    indent=2,
                )
                + "\n"
            ).encode(),
        )
    elif command == "export":
        rows = [
            case.model_dump(
                mode="json", exclude=set(Annotation.model_fields) if args.blind else None
            )
            for case in cases
        ]
        if args.format == "jsonl":
            _write(
                args.output,
                "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode(),
            )
        else:
            with args.output.open("x", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(
                    {
                        key: json.dumps(value, ensure_ascii=False)
                        if isinstance(value, (list, dict))
                        else value
                        for key, value in row.items()
                    }
                    for row in rows
                )
    elif command in {"review", "adjudicate"}:
        case = {row.case_id: row for row in cases}[args.case_id]
        append_review(
            args.journal,
            cases,
            ReviewEvent(
                case_id=case.case_id,
                case_sha256=digest(case.model_dump_json().encode()),
                reviewer=args.reviewer,
                kind="review" if command == "review" else "adjudication",
                timestamp_utc=datetime.now(UTC),
                annotation=Annotation.model_validate_json(args.annotation.read_bytes()),
            ),
        )
    elif command in {"review-status", "export-reviewed"}:
        events = read_rows(args.journal, ReviewEvent) if args.journal.exists() else []
        approved, disputed = resolve(cases, events)
        if command == "export-reviewed":
            if not approved:
                raise ValueError("No resolved human annotations are available.")
            _write(args.output, jsonl(approved))
            return
        _print(
            {
                "candidate": len(cases) - len(approved),
                "reviewed": len(approved)
                - sum(case.review_status == "adjudicated" for case in approved),
                "adjudicated": sum(case.review_status == "adjudicated" for case in approved),
                "disputed": disputed,
                "review_events": len(events),
            }
        )


if __name__ == "__main__":
    raise SystemExit(main())
