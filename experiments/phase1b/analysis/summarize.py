"""Aggregate a Phase 1B run locally into summary.json."""

import argparse
import json
import sys
from pathlib import Path

from ..runners.journal import atomic_json, locked_run, read_events
from .metrics import summarize


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    args = parser.parse_args(argv)

    directory = args.run_directory
    try:
        with locked_run(directory):
            manifest = json.loads((directory / "manifest.json").read_bytes())
            records = list(read_events(directory / "events.jsonl"))
            if not records:
                raise ValueError("The run has no recorded attempts.")
            summary = summarize(manifest, records)
            output = directory / "summary.json"
            atomic_json(output, summary)
    except (OSError, ValueError, KeyError) as error:
        print(f"Could not summarize the run ({error}).", file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
