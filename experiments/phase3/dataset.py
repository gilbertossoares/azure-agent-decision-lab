"""Validation, family partitioning, review projection, and release manifests."""

import fcntl
import json
import os
import random
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .schema import Annotation, Case, ReviewEvent

SPLITS = {"development": 0.50, "calibration": 0.25, "held-out": 0.25}
SEED = 317


def read_rows(path: Path, kind: type[Case] | type[ReviewEvent]) -> list:
    return [
        kind.model_validate_json(line) for line in path.read_bytes().splitlines() if line.strip()
    ]


def jsonl(rows: Iterable[Case | ReviewEvent]) -> bytes:
    return "".join(row.model_dump_json() + "\n" for row in rows).encode()


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def fingerprint(case: Case) -> str:
    def normalize(text: str) -> str:
        return " ".join(unicodedata.normalize("NFKC", text).casefold().split())

    signature = [
        sorted((name, normalize(value)) for name, value in case.state.items()),
        normalize(case.question),
        sorted((key, normalize(value)) for key, value in case.available_options.items()),
    ]
    return digest(json.dumps(signature, ensure_ascii=False).encode())


def duplicates(cases: Iterable[Case]) -> list[list[str]]:
    groups = defaultdict(list)
    for case in cases:
        groups[fingerprint(case)].append(case.case_id)
    return sorted(sorted(ids) for ids in groups.values() if len(ids) > 1)


def validate(cases: list[Case], *, candidates_only: bool = False) -> None:
    if not cases or len({case.case_id for case in cases}) != len(cases):
        raise ValueError("A nonempty dataset with unique case IDs is required.")
    if len({c.dataset_version for c in cases}) != 1:
        raise ValueError("Only one dataset version may be processed at a time.")
    owners = defaultdict(set)
    for case in cases:
        owners[case.semantic_family_id].add(case.scenario)
        if candidates_only and case.review_status != "candidate":
            raise ValueError("The input file must contain original candidates.")
    if any(len(scenarios) > 1 for scenarios in owners.values()):
        raise ValueError("A semantic family cannot cross scenarios.")
    if pairs := duplicates(cases):
        raise ValueError(f"Duplicate input cases: {pairs}")


def _dimensions(case: Case) -> tuple[str, ...]:
    scenario = case.scenario
    return (
        f"scenario/{scenario}",
        f"class/{scenario}/{case.expected_label}",
        f"difficulty/{scenario}/{case.difficulty}",
        f"language/{scenario}/{case.language}",
    )


def coverage(cases: list[Case]) -> dict:
    return {
        "cases": len(cases),
        "families": len({row.semantic_family_id for row in cases}),
        "review_status": dict(sorted(Counter(case.review_status for case in cases).items())),
        "strata": dict(sorted(Counter(key for row in cases for key in _dimensions(row)).items())),
    }


def audit_partitions(partitions: dict[str, list[Case]]) -> None:
    if partitions.keys() != SPLITS.keys():
        raise ValueError("Expected development, calibration, and held-out partitions.")
    owners = {}
    for split, rows in partitions.items():
        for case in rows:
            for key in (("family", case.semantic_family_id), ("content", fingerprint(case))):
                if owners.setdefault(key, split) != split:
                    raise ValueError(f"Cross-partition {key[0]} leakage.")
    validate([case for rows in partitions.values() for case in rows])


def partition(cases: list[Case], *, seed: int = SEED) -> dict[str, list[Case]]:
    validate(cases)
    groups = defaultdict(list)
    for case in sorted(cases, key=lambda case: case.case_id):
        groups[case.semantic_family_id].append(case)
    ids = sorted(groups)
    random.Random(seed).shuffle(ids)
    ids.sort(key=lambda key: len(groups[key]), reverse=True)
    totals = Counter(dim for case in cases for dim in _dimensions(case))
    counts = {split: Counter() for split in SPLITS}
    output: dict[str, list[Case]] = {split: [] for split in SPLITS}
    targets = {
        "development": round(len(cases) * 0.50),
        "calibration": round(len(cases) * 0.25),
    }
    targets["held-out"] = len(cases) - sum(targets.values())

    for family in ids:
        rows = groups[family]
        change = Counter(dim for case in rows for dim in _dimensions(case))

        def loss(split: str, change: Counter = change) -> float:
            # Incremental weighted squared error across the requested marginals.
            total = 0.0
            for key, delta in change.items():
                goal = SPLITS[split] * totals[key]
                error = counts[split][key] - goal
                total += ((error + delta) ** 2 - error**2) / max(1, goal)
            return total

        feasible = [split for split in SPLITS if len(output[split]) + len(rows) <= targets[split]]
        chosen = min(feasible or SPLITS, key=loss)
        output[chosen].extend(rows)
        counts[chosen].update(change)
    for rows in output.values():
        rows.sort(key=lambda case: case.case_id)
    audit_partitions(output)
    return output


def split_coverage(parts: dict[str, list[Case]]) -> dict:
    total = sum(map(len, parts.values()))
    strata = Counter(key for rows in parts.values() for case in rows for key in _dimensions(case))
    report = {}
    for name, rows in parts.items():
        observed = coverage(rows)
        ratio = SPLITS[name]
        report[name] = {
            **observed,
            "target_cases": total * ratio,
            "case_delta": len(rows) - total * ratio,
            "strata_delta": {
                key: observed["strata"].get(key, 0) - size * ratio
                for key, size in sorted(strata.items())
            },
        }
    return report


def _reviewed(case: Case, annotation: Annotation, *, adjudicated: bool = False) -> Case:
    return Case.model_validate(
        {
            **case.model_dump(),
            **annotation.model_dump(),
            "review_status": "adjudicated" if adjudicated else "reviewed",
            "annotation_provenance": "human_adjudication" if adjudicated else "human_review",
        }
    )


def _judgment(annotation: Annotation) -> tuple:
    return (
        annotation.expected_label,
        frozenset(annotation.acceptable_labels),
        annotation.expected_ordinal_class,
        annotation.expected_abstention,
        annotation.abstention_reason,
        annotation.risk_category,
    )


def resolve(cases: list[Case], events: list[ReviewEvent]) -> tuple[list[Case], dict]:
    validate(cases, candidates_only=True)
    originals = {case.case_id: case for case in cases}
    reviews: dict[str, dict[str, ReviewEvent]] = defaultdict(dict)
    adjudications: dict[str, ReviewEvent] = {}
    for event in events:
        case = originals.get(event.case_id)
        if case is None or digest(case.model_dump_json().encode()) != event.case_sha256:
            raise ValueError("A review refers to an unknown or changed candidate.")
        _reviewed(case, event.annotation, adjudicated=event.kind == "adjudication")
        votes = reviews[case.case_id]
        if case.case_id in adjudications:
            raise ValueError("An adjudicated case requires a new dataset version to reopen.")
        if event.kind == "adjudication":
            if len({_judgment(vote.annotation) for vote in votes.values()}) < 2:
                raise ValueError("Adjudication requires a recorded disagreement.")
            adjudications[case.case_id] = event
        else:
            votes[event.reviewer] = event
    resolved = []
    disputed = {}
    for case in cases:
        votes = reviews[case.case_id]
        if decision := adjudications.get(case.case_id):
            resolved.append(_reviewed(case, decision.annotation, adjudicated=True))
        elif len({_judgment(vote.annotation) for vote in votes.values()}) > 1:
            disputed[case.case_id] = {
                alias: vote.annotation.model_dump() for alias, vote in votes.items()
            }
        elif votes:
            resolved.append(_reviewed(case, next(iter(votes.values())).annotation))
    return resolved, disputed


def append_review(path: Path, cases: list[Case], event: ReviewEvent) -> None:
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        events = [ReviewEvent.model_validate_json(line) for line in handle if line.strip()]
        resolve(cases, [*events, event])
        handle.write(event.model_dump_json() + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def freeze(candidates: Path, journal: Path, target: Path, *, seed: int = SEED) -> dict:
    if not journal.is_file():
        raise ValueError("A resolved human review journal is required before freezing.")
    candidate_bytes, journal_bytes = candidates.read_bytes(), journal.read_bytes()
    cases = [
        Case.model_validate_json(line) for line in candidate_bytes.splitlines() if line.strip()
    ]
    events = [
        ReviewEvent.model_validate_json(line) for line in journal_bytes.splitlines() if line.strip()
    ]
    approved, disputed = resolve(cases, events)
    if len(approved) != len(cases) or disputed:
        raise ValueError("Every candidate must have a resolved human annotation before freezing.")
    parts = partition(approved, seed=seed)
    if any(not rows for rows in parts.values()):
        raise ValueError("A release needs at least one family in each partition.")
    if target.exists():
        raise FileExistsError("Choose an unused dataset release directory.")
    with TemporaryDirectory(dir=target.parent) as temporary:
        release = Path(temporary) / "release"
        release.mkdir()
        files = {}
        for name, rows in parts.items():
            data = jsonl(rows)
            filename = f"{name}.jsonl"
            (release / filename).write_bytes(data)
            files[filename] = digest(data)
        manifest = {
            "schema": 1,
            "status": "frozen",
            "dataset_version": cases[0].dataset_version,
            "partition_algorithm": "family-marginals-v1",
            "seed": seed,
            "files": files,
            "cases": len(cases),
            "source": {
                "candidates_sha256": digest(candidate_bytes),
                "review_journal_sha256": digest(journal_bytes),
            },
            "coverage": split_coverage(parts),
        }
        (release / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        release.rename(target)
    return manifest


def verify_release(directory: Path) -> dict:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if (
        manifest.get("schema") != 1
        or manifest.get("status") != "frozen"
        or manifest.get("partition_algorithm") != "family-marginals-v1"
        or manifest["files"].keys() != {f"{name}.jsonl" for name in SPLITS}
    ):
        raise ValueError("Unexpected release manifest.")
    parts = {}
    for name in SPLITS:
        path = directory / f"{name}.jsonl"
        data = path.read_bytes()
        if digest(data) != manifest["files"][path.name]:
            raise ValueError(f"SHA-256 mismatch: {path.name}")
        parts[name] = [Case.model_validate_json(line) for line in data.splitlines() if line.strip()]
    audit_partitions(parts)
    cases = [case for rows in parts.values() for case in rows]
    if (
        any(
            case.review_status == "candidate" or case.dataset_version != manifest["dataset_version"]
            for case in cases
        )
        or len(cases) != manifest["cases"]
        or manifest["coverage"] != split_coverage(parts)
    ):
        raise ValueError("Release records and manifest disagree.")
    return manifest
