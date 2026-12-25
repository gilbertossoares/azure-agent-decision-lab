import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from datasets.scripts.manage import main
from experiments.phase3.candidates import QUOTAS, generate
from experiments.phase3.dataset import (
    SPLITS,
    audit_partitions,
    digest,
    duplicates,
    freeze,
    jsonl,
    partition,
    resolve,
    validate,
    verify_release,
)
from experiments.phase3.schema import ABSTAIN, Annotation, Case, ReviewEvent


@pytest.fixture(scope="module")
def candidates():
    return generate()


def _annotation(case, **changes):
    return Annotation.model_validate(
        {**case.model_dump(include=set(Annotation.model_fields)), **changes}
    )


def _event(case, reviewer="fixture-reviewer", kind="review", annotation=None):
    return ReviewEvent(
        case_id=case.case_id,
        case_sha256=digest(case.model_dump_json().encode()),
        reviewer=reviewer,
        kind=kind,
        timestamp_utc=datetime(2026, 1, 1, tzinfo=UTC),
        annotation=annotation or _annotation(case),
    )


def test_candidate_quality_and_reproducibility(candidates):
    validate(candidates, candidates_only=True)
    assert len(candidates) == 600
    assert not duplicates(candidates)
    for scenario in {case.scenario for case in candidates}:
        rows = [row for row in candidates if row.scenario == scenario]
        assert Counter(row.difficulty for row in rows) == QUOTAS
        assert Counter(row.language for row in rows) == {"en-US": 75, "pt-BR": 75}
        assert all(row.review_status == "candidate" for row in rows)
        assert all(row.request().questions["decision"].type == "choice" for row in rows)
    from datasets.scripts.manage import CANDIDATES

    assert CANDIDATES.read_bytes() == jsonl(candidates)


def test_schema_rejects_invalid_labels_status_and_evidence(candidates):
    case = candidates[0]
    for change in (
        {"expected_label": "unknown"},
        {"expected_abstention": True, "expected_label": ABSTAIN},
        {"review_status": "reviewed"},
        {"evidence": ["not_a_field"]},
        {"expected_ordinal_class": 0},
    ):
        with pytest.raises(ValidationError):
            Case.model_validate({**case.model_dump(), **change})


def test_duplicate_case_ids_and_normalized_duplicates(candidates):
    with pytest.raises(ValueError, match="unique case IDs"):
        validate([candidates[0], candidates[0]])
    altered = candidates[0].model_copy(
        update={
            "case_id": "different-id",
            "semantic_family_id": "different-family",
            "question": f"  {candidates[0].question.upper()}  ",
        }
    )
    assert duplicates([candidates[0], altered]) == [["agent_routing-001-en-US", "different-id"]]
    with pytest.raises(ValueError, match="content leakage"):
        audit_partitions({"development": [candidates[0]], "calibration": [altered], "held-out": []})


def test_partitions_reproducible_and_detect_family_leakage(candidates):
    result = partition(candidates)
    assert result == partition(list(reversed(candidates)))
    assert list(map(len, result.values())) == [300, 150, 150]
    assert sum(len({case.semantic_family_id for case in rows}) for rows in result.values()) == 80
    audit_partitions(result)
    first = candidates[0]
    sibling = next(
        case
        for case in candidates
        if (case.case_id != first.case_id and case.semantic_family_id == first.semantic_family_id)
    )
    with pytest.raises(ValueError, match="family leakage"):
        audit_partitions({"development": [first], "calibration": [sibling], "held-out": []})


def test_review_correction_conflict_adjudication_and_changed_candidate(candidates):
    case = candidates[0]
    baseline = _event(case)
    corrected = _annotation(case, expected_label="access")
    vote = _event(case, "fixture-second", annotation=corrected)
    approved, disputed = resolve([case], [baseline])
    assert approved[0].review_status == "reviewed" and not disputed
    approved, disputed = resolve([case], [baseline, vote])
    assert not approved and case.case_id in disputed
    adjudication = _event(case, "fixture-editor", "adjudication", corrected)
    approved, disputed = resolve([case], [baseline, vote, adjudication])
    assert approved[0].review_status == "adjudicated" and approved[0].expected_label == "access"
    assert case.review_status == "candidate" and not disputed
    with pytest.raises(ValueError, match="recorded disagreement"):
        resolve([case], [baseline, adjudication])
    changed = case.model_copy(update={"question": "Changed?"})
    with pytest.raises(ValueError, match="changed candidate"):
        resolve([changed], [baseline])


def test_freeze_requires_human_review_and_verifies_hashes(candidates, tmp_path):
    cases = list({case.semantic_family_id: case for case in candidates}.values())[:8]
    path, journal, release = (
        tmp_path / name for name in ("candidates.jsonl", "reviews.jsonl", "release")
    )
    path.write_bytes(jsonl(cases))
    journal.touch()
    with pytest.raises(ValueError, match="resolved human annotation"):
        freeze(path, journal, release)
    assert not release.exists()
    journal.write_bytes(jsonl(_event(case) for case in cases))
    manifest = freeze(path, journal, release)
    assert manifest == verify_release(release)
    assert manifest["source"]["candidates_sha256"] == digest(path.read_bytes())
    actual = {path.stem for path in release.glob("*.jsonl")}
    assert actual == SPLITS.keys()
    (release / "development.jsonl").write_text("replaced")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_release(release)


def test_blind_export_and_explicit_attestation(tmp_path):
    output = tmp_path / "blind.jsonl"
    assert main(["export", "--blind", "--output", str(output)]) == 0
    row = json.loads(output.read_text().splitlines()[0])
    assert "expected_label" not in row and "annotation_rationale" not in row
    assert row["review_status"] == "candidate"
    with pytest.raises(SystemExit) as error:
        main(
            [
                "review",
                "--case-id",
                row["case_id"],
                "--reviewer",
                "fixture",
                "--annotation",
                str(output),
            ]
        )
    assert error.value.code == 2


def test_preparation_manifest_and_published_preview(tmp_path):
    root = Path(__file__).resolve().parents[2]
    manifest = json.loads((root / "datasets/manifests/phase3-preparation.json").read_bytes())
    assert manifest["status"] == "candidate_only"
    assert manifest["reviewed_cases"] == 0 and manifest["adjudicated_cases"] == 0
    assert not manifest["benchmark_executed"]
    for name, expected in manifest["sha256"].items():
        assert digest((root / name).read_bytes()) == expected
    preview = root / "datasets/partitions/candidate-preview.json"
    assert main(["audit-preview", "--preview", str(preview)]) == 0
    fresh = tmp_path / "fresh.json"
    assert main(["partition", "--output", str(fresh)]) == 0
    assert fresh.read_bytes() == preview.read_bytes()
