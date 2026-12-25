"""Build and verify a release with physically separate inputs and references."""

import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.phase3.dataset import (
    SEED,
    SPLITS,
    audit_partitions,
    digest,
    partition,
    split_coverage,
)
from experiments.phase3.metrics import Prediction, align, evaluate
from experiments.phase3.schema import Case

from .family_metrics import by_family
from .review import ReviewStore, Snapshot
from .risk import ReviewedCase, StudioAnnotation

REFERENCE = {
    "expected_label",
    "acceptable_labels",
    "expected_ordinal_class",
    "expected_abstention",
    "abstention_reason",
}
RESERVED = set(StudioAnnotation.model_fields) | {"review_status", "annotation_provenance"}
SCHEMA = "phase3b-separated-v1"


def input_record(case: Case) -> dict:
    if RESERVED & case.state.keys():
        raise ValueError("State contains reserved evaluation fields. Correct the candidate source.")
    return {
        "case_id": case.case_id,
        "request": case.request().model_dump(mode="json", exclude_none=True),
    }


def _lines(rows) -> bytes:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode()


def _grouped_cases(store: ReviewStore, snapshot: Snapshot) -> list[Case]:
    parent = {case.semantic_family_id: case.semantic_family_id for case in store.cases.values()}

    def root(family: str) -> str:
        while parent[family] != family:
            family = parent[family]
        return family

    def link(left: str, right: str) -> None:
        first, second = sorted((root(left), root(right)))
        parent[second] = first

    for event in snapshot.events:
        if event.kind == "link_families":
            link(store.cases[event.subject].semantic_family_id, event.related_family)
    for issue_id, event in snapshot.resolutions.items():
        families = store.issues[issue_id]["families"]
        if event.resolution == "related" and len(families) == 2:
            link(*families)
        if event.resolution == "excluded":
            selected = set(families)
            if not any(
                store.cases[key].semantic_family_id in selected for key in snapshot.rejected
            ):
                raise ValueError("An exclusion disposition requires an actual rejected case.")
            for pair in [*store.audit["pairs"], *store.audit.get("historical_pairs", [])]:
                left, right = pair["left"], pair["right"]
                if {
                    store.cases[left].semantic_family_id,
                    store.cases[right].semantic_family_id,
                } == selected:
                    if left not in snapshot.rejected and right not in snapshot.rejected:
                        raise ValueError(
                            "Exclusion does not resolve every flagged pair for an audit issue."
                        )
    return [
        case.model_copy(update={"semantic_family_id": root(case.semantic_family_id)})
        for case in snapshot.approved.values()
        if case.case_id not in snapshot.rejected
    ]


def freeze_release(
    store: ReviewStore,
    output: Path,
    guidelines: Path,
    *,
    guidelines_version: str,
    seed: int = SEED,
) -> dict:
    snapshot = store.snapshot()
    unresolved = [
        case_id
        for case_id in store.cases
        if snapshot.status(case_id) not in {"reviewed", "adjudicated", "rejected"}
    ]
    blockers = [
        key
        for key, issue in store.issues.items()
        if (issue["priority"] == "blocker" or "cross_partition" in issue["flags"])
        and key not in snapshot.resolutions
    ]
    if unresolved or blockers:
        raise ValueError(
            f"Freeze blocked by {len(unresolved)} unresolved cases "
            f"and {len(blockers)} unresolved audit issues."
        )
    cases = _grouped_cases(store, snapshot)
    if not cases:
        raise ValueError("At least one approved case is required.")
    members = defaultdict(set)
    for case in cases:
        members[case.semantic_family_id].add(store.assignments[case.case_id])
    repartition = any(len(splits) > 1 for splits in members.values())
    parts = (
        partition(cases, seed=seed)
        if repartition
        else {
            split: [case for case in cases if store.assignments[case.case_id] == split]
            for split in SPLITS
        }
    )
    if any(not rows for rows in parts.values()):
        raise ValueError("An approved release requires records in all three partitions.")
    audit_partitions(parts)
    if output.exists():
        raise FileExistsError("Choose a new release directory.")
    vote_metadata = defaultdict(list)
    for vote in snapshot.votes:
        vote_metadata[vote.case_id].append(vote.model_dump(mode="json"))
    with TemporaryDirectory(dir=output.parent) as temporary:
        root = Path(temporary) / "release"
        root.mkdir()
        hashes = {}

        def write(name: str, data: bytes) -> None:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            hashes[name] = digest(data)

        for split, rows in parts.items():
            rows.sort(key=lambda case: case.case_id)
            write(f"inputs/{split}.jsonl", _lines(input_record(case) for case in rows))
            write(
                f"ground-truth/{split}.jsonl",
                _lines(
                    {"case_id": case.case_id, **case.model_dump(mode="json", include=REFERENCE)}
                    for case in rows
                ),
            )
            write(
                f"annotations/{split}.jsonl",
                _lines(
                    {
                        **case.model_dump(
                            mode="json",
                            exclude={"state", "question", "available_options", *REFERENCE},
                        ),
                        "original_family_id": store.cases[case.case_id].semantic_family_id,
                        "votes": vote_metadata[case.case_id],
                    }
                    for case in rows
                ),
            )
        write(
            "annotations/studio-history.jsonl",
            _lines(event.model_dump(mode="json") for event in snapshot.events),
        )
        write(
            "annotations/review-event-history.jsonl",
            _lines(vote.model_dump(mode="json") for vote in snapshot.votes),
        )
        write("annotations/guidelines.md", guidelines.read_bytes())
        original = guidelines.parent / "annotation.md"
        if original.is_file() and original != guidelines:
            write("annotations/guidelines-base.md", original.read_bytes())
        manifest = {
            "schema": SCHEMA,
            "status": "frozen",
            "dataset_version": cases[0].dataset_version,
            "guidelines_version": guidelines_version,
            "files": hashes,
            "source": {
                "candidates_sha256": store.candidate_hash,
                "preview_sha256": store.preview_hash,
                "audit_sha256": store.audit_hash,
            },
            "requires_repartition": repartition,
            "seed": seed if repartition else None,
            "coverage": split_coverage(parts),
            "excluded": sorted(snapshot.rejected),
            "unresolved_screening_issues": sorted(
                store.issues.keys() - snapshot.resolutions.keys()
            ),
        }
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        root.rename(output)
    return manifest


def _read(directory: Path, name: str) -> list[dict]:
    return [
        json.loads(line) for line in (directory / name).read_bytes().splitlines() if line.strip()
    ]


def _reconstruct(directory: Path, split: str) -> list[Case]:
    references = _read(directory, f"ground-truth/{split}.jsonl")
    inputs = _read(directory, f"inputs/{split}.jsonl")
    metadata = _read(directory, f"annotations/{split}.jsonl")
    lookup = [{row["case_id"]: row for row in rows} for rows in (inputs, references, metadata)]
    key_sets = [index.keys() for index in lookup]
    if not all(keys == key_sets[0] for keys in key_sets) or any(
        len(rows) != len(lookup[i]) for i, rows in enumerate((inputs, references, metadata))
    ):
        raise ValueError("Release inputs, ground truth and annotation IDs do not match.")
    cases = []
    for item in inputs:
        case_id = item["case_id"]
        question = item["request"]["questions"]["decision"]
        fields = {
            key: value
            for key, value in lookup[2][case_id].items()
            if key not in {"votes", "original_family_id"}
        }
        model = ReviewedCase if "risk_rubric_version" in fields else Case
        case = model.model_validate(
            {
                **fields,
                **lookup[1][case_id],
                "state": item["request"]["state"],
                "question": question["instructions"],
                "available_options": question["criteria"],
            }
        )
        if input_record(case) != item or set(lookup[1][case_id]) != {"case_id", *REFERENCE}:
            raise ValueError("Unexpected fields in inputs or ground truth.")
        cases.append(case)
    return cases


def verify(directory: Path) -> tuple[dict, dict[str, list[Case]]]:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    required = {
        f"{folder}/{split}.jsonl"
        for folder in ("inputs", "ground-truth", "annotations")
        for split in SPLITS
    } | {
        "annotations/studio-history.jsonl",
        "annotations/review-event-history.jsonl",
        "annotations/guidelines.md",
    }
    files = set(manifest["files"])
    if (
        manifest.get("schema") != SCHEMA
        or manifest.get("status") != "frozen"
        or not required <= files <= required | {"annotations/guidelines-base.md"}
    ):
        raise ValueError("Unexpected or incomplete Phase 3B release manifest.")
    for name, expected in manifest["files"].items():
        if digest((directory / name).read_bytes()) != expected:
            raise ValueError(f"SHA-256 mismatch for {name}.")
    parts = {split: _reconstruct(directory, split) for split in SPLITS}
    audit_partitions(parts)
    if manifest["coverage"] != split_coverage(parts) or any(
        case.review_status == "candidate" or case.dataset_version != manifest["dataset_version"]
        for rows in parts.values()
        for case in rows
    ):
        raise ValueError("Release coverage, review status, or version does not match its manifest.")
    return manifest, parts


def score_saved(directory: Path, split: str, predictions: Path) -> dict:
    _, parts = verify(directory)
    cases = parts[split]
    rows = [
        Prediction.model_validate_json(line)
        for line in predictions.read_bytes().splitlines()
        if line.strip()
    ]
    joined = align(cases, rows)
    result = {}
    for scenario in sorted({case.scenario for case in cases}):
        group = [row for row in joined if row.case.scenario == scenario]
        result[scenario] = {**evaluate(group), "family_summary": by_family(group)}
    return result
