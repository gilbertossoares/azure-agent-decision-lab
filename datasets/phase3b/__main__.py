"""Run local audit and verified release operations."""

import argparse
import json
from pathlib import Path

from experiments.phase3.dataset import SPLITS, digest, read_rows
from experiments.phase3.schema import Case

from . import config
from .audit import AuditConfig, assignments_for, build_audit
from .release import freeze_release, score_saved, verify
from .review import ReviewStore


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit")
    audit.add_argument("--output", type=Path, required=True)
    audit.add_argument("--lexical-threshold", type=float, default=AuditConfig().lexical_threshold)
    audit.add_argument("--embeddings", type=Path)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--output", type=Path, required=True)
    freeze.add_argument("--candidate-version", choices=("0.1.0", "0.2.0"), default="0.1.0")
    freeze.add_argument("--audit", type=Path)
    freeze.add_argument("--journal", type=Path)
    freeze.add_argument("--confirm-release", action="store_true", required=True)
    check = commands.add_parser("verify")
    check.add_argument("directory", type=Path)
    score = commands.add_parser("score-saved")
    score.add_argument("directory", type=Path)
    score.add_argument("--split", choices=list(SPLITS), required=True)
    score.add_argument("--predictions", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "audit":
            cases = read_rows(config.CANDIDATES, Case)
            case_hash = digest(config.CANDIDATES.read_bytes())
            preview = config.PREVIEW.read_bytes()
            result = build_audit(
                cases,
                assignments_for(cases, json.loads(preview), case_hash),
                candidate_hash=case_hash,
                preview_hash=digest(preview),
                config=AuditConfig(lexical_threshold=args.lexical_threshold),
                embeddings_path=args.embeddings,
            )
            with args.output.open("x", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False, separators=(",", ":"))
                handle.write("\n")
            print(args.output)
        elif args.command == "freeze":
            files = config.dataset_files(args.candidate_version)
            store = ReviewStore(
                files.candidates,
                files.preview,
                args.audit or files.audit,
                args.journal or files.journal,
                files.legacy,
            )
            baseline = json.loads(files.audit.read_bytes())
            baseline_issues = {
                row["id"] for row in baseline["issues"] if "cross_partition" in row["flags"]
            }
            if not baseline_issues <= store.issues.keys():
                raise ValueError(
                    "The selected audit omits issues from the published baseline audit."
                )
            print(
                json.dumps(
                    freeze_release(
                        store,
                        args.output,
                        config.GUIDELINES,
                        guidelines_version=config.GUIDELINES_VERSION,
                    ),
                    indent=2,
                )
            )
        elif args.command == "verify":
            print(json.dumps(verify(args.directory)[0], indent=2))
        else:
            print(json.dumps(score_saved(args.directory, args.split, args.predictions), indent=2))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
