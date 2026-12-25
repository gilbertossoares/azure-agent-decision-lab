import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from datasets.phase3b import config, probe
from datasets.phase3b.audit import AuditConfig, assignments_for, build_audit
from datasets.phase3b.release import freeze_release, input_record, score_saved, verify
from datasets.phase3b.review import ReviewStore, Submission
from datasets.phase3b.studio import create_app
from experiments.phase3.candidates import generate
from experiments.phase3.dataset import SPLITS, digest, jsonl
from experiments.phase3.schema import Annotation


def annotation(case, **changes):
    return {
        **case.model_dump(include=set(Annotation.model_fields)),
        "risk_rationale": "Fixture risk evidence.",
        "risk_rubric_version": "2.0.0",
        **changes,
    }


def submission(case, kind="review", reviewer="fixture-a", **kwargs):
    return {
        "subject": case.case_id,
        "reviewer": reviewer,
        "kind": kind,
        "attest_human": True,
        **kwargs,
    }


@pytest.fixture
def workspace(tmp_path):
    groups = {}
    for case in generate():
        if case.scenario == "agent_routing":
            groups.setdefault(case.semantic_family_id, case)
    cases = list(groups.values())[:10]
    paths = [
        tmp_path / filename
        for filename in ("cases.jsonl", "preview.json", "audit.json", "journal.jsonl")
    ]
    candidates, preview_path, audit_path, journal = paths
    candidates.write_bytes(jsonl(cases))
    assignments = {
        split: [case.case_id for case in cases[offset::3]] for offset, split in enumerate(SPLITS)
    }
    preview = {
        "status": "candidate_preview",
        "candidates_sha256": digest(candidates.read_bytes()),
        "assignments": assignments,
    }
    preview_path.write_text(json.dumps(preview))
    report = build_audit(
        cases,
        assignments_for(cases, preview, preview["candidates_sha256"]),
        candidate_hash=preview["candidates_sha256"],
        preview_hash=digest(preview_path.read_bytes()),
        config=AuditConfig(lexical_threshold=0.88),
    )
    audit_path.write_text(json.dumps(report))
    return ReviewStore(*paths), cases, paths


def test_audit_duplicates_similarity_conflicting_labels_and_partition_flags(tmp_path):
    first = generate()[0]
    duplicate = first.model_copy(
        update={
            "case_id": "duplicate",
            "semantic_family_id": "new-family",
            "expected_label": "access",
        }
    )
    normalized = duplicate.model_copy(
        update={
            "case_id": "normalized",
            "question": "  " + duplicate.question.upper(),
        }
    )
    near = first.model_copy(
        update={
            "case_id": "near",
            "semantic_family_id": "further-family",
            "state": {**first.state, "context": "Another fictional exercise."},
        }
    )
    cases = [first, duplicate, normalized, near]
    split = {
        first.case_id: "development",
        "duplicate": "held-out",
        "normalized": "held-out",
        "near": "calibration",
    }
    output = build_audit(cases, split, candidate_hash="a", preview_hash="b")
    assert output == build_audit(list(reversed(cases)), split, candidate_hash="a", preview_hash="b")
    assert output["pair_counts"]["exact"] == 1
    assert output["pair_counts"]["normalized_exact"] == 3
    assert output["pair_counts"]["disjoint_label_sets"] >= 2
    assert all(issue["priority"] == "blocker" for issue in output["issues"])

    vectors = tmp_path / "vectors.npz"
    np.savez(
        vectors,
        case_ids=[row.case_id for row in cases],
        embeddings=np.ones((4, 3)),
        model="test-local-v1",
        dataset_sha256="a",
    )
    with_embeddings = build_audit(
        cases,
        split,
        candidate_hash="a",
        preview_hash="b",
        embeddings_path=vectors,
    )
    assert with_embeddings["pair_counts"]["embedding_near"] == 6
    assert with_embeddings["configuration"]["embeddings"]["model"] == "test-local-v1"
    with pytest.raises(ValueError, match="metadata"):
        build_audit(
            cases, split, candidate_hash="changed", preview_hash="b", embeddings_path=vectors
        )


def test_blind_routes_review_history_correction_and_resume(workspace):
    store, cases, paths = workspace
    case = cases[0]
    client = TestClient(create_app(store))
    detail = f"/api/cases/{case.case_id}"
    compare = f"{detail}/comparison?reviewer=fixture-a"
    assert client.get("/").status_code == 200
    assert client.get("/assets/studio.js").status_code == 200
    body = client.get(detail).json()
    assert set(body) == {
        "case_id",
        "family",
        "scenario",
        "language",
        "state",
        "question",
        "available_options",
    }
    assert client.get(compare).status_code == 403
    assert client.get("/api/progress").json()["status"] == {"candidate": len(cases)}
    absent = submission(case, annotation=annotation(case))
    del absent["attest_human"]
    assert client.post("/api/events", json=absent).status_code == 422
    assert not paths[-1].exists()

    first = submission(case, annotation=annotation(case))
    assert client.post("/api/events", json=first).status_code == 201
    original = client.get(compare).json()
    assert original["agreement"] is True
    assert client.get(f"{detail}/comparison?reviewer=fixture-b").status_code == 403
    corrected = submission(case, annotation=annotation(case, expected_label="access"))
    assert client.post("/api/events", json=corrected).status_code == 409
    assert (
        client.post(
            "/api/events", json={**corrected, "note": "Corrected scope in fixture."}
        ).status_code
        == 201
    )
    restarted = TestClient(create_app(ReviewStore(*paths)))
    result = restarted.get(compare).json()
    assert result["canonical_agreement"] is False
    assert [row["annotation"]["expected_label"] for row in result["history"]] == [
        "billing",
        "access",
    ]
    assert restarted.get("/api/progress?reviewer=fixture-a").json()["resume"] == case.case_id
    assert len(restarted.get("/api/export/jsonl?reviewer=fixture-a").text.splitlines()) == 2
    assert "timestamp_utc" in restarted.get("/api/export/csv?reviewer=fixture-a").text
    assert "case_sha256" in restarted.get("/api/export/legacy?reviewer=fixture-a").text
    assert (
        client.post("/api/events", headers={"Origin": "https://other.test"}, json=first).status_code
        == 403
    )


def test_referral_invalid_disagreement_adjudication_and_rejection(workspace):
    store, cases, _ = workspace
    case, rejected = cases[:2]
    client = TestClient(create_app(store))

    def send(payload, code=201):
        assert client.post("/api/events", json=payload).status_code == code

    send(submission(case, "refer", note="A second interpretation is needed."))
    send(submission(case, annotation=annotation(case)))
    assert store.snapshot().status(case.case_id) == "referred"
    send(
        submission(case, reviewer="fixture-b", annotation=annotation(case, expected_label="access"))
    )
    assert store.snapshot().status(case.case_id) == "conflict"
    send(
        submission(
            case,
            "adjudication",
            "fixture-c",
            note="Fixture selected canonical.",
            annotation=annotation(case),
        )
    )
    assert store.snapshot().status(case.case_id) == "adjudicated"
    send(submission(rejected, "invalid", note="Scope is malformed.", evidence=["observation"]))
    assert store.snapshot().status(rejected.case_id) == "invalid"
    send(
        submission(rejected, "reject", note="Exclude malformed fixture.", evidence=["observation"])
    )
    assert store.snapshot().status(rejected.case_id) == "rejected"
    send(submission(rejected, annotation=annotation(rejected)), code=409)


def test_release_gate_lineage_input_separation_and_saved_prediction_join(workspace, tmp_path):
    store, cases, paths = workspace
    target = tmp_path / "release"
    with pytest.raises(ValueError, match="Freeze blocked"):
        freeze_release(store, target, config.GUIDELINES, guidelines_version="fixture")
    preview = paths[1].read_bytes()
    for case in cases[:-1]:
        store.append(Submission.model_validate(submission(case, annotation=annotation(case))))
    store.append(
        Submission.model_validate(
            submission(
                cases[-1],
                "reject",
                note="Exclude a deliberately rejected test record.",
                evidence=["observation"],
            )
        )
    )
    frozen = freeze_release(store, target, config.GUIDELINES, guidelines_version="fixture")
    manifest, parts = verify(target)
    assert frozen == manifest
    assert paths[1].read_bytes() == preview and not manifest["requires_repartition"]
    assert manifest["excluded"] == [cases[-1].case_id]
    rows = [
        json.loads(line) for line in (target / "inputs/held-out.jsonl").read_text().splitlines()
    ]
    for item in rows:
        assert item.keys() == {"case_id", "request"}
        assert item["request"].keys() == {"state", "questions"}
        assert item["request"]["questions"]["decision"].keys() == {
            "type",
            "instructions",
            "criteria",
        }
        serialized = json.dumps(item)
        for key in ("expected_label", "annotation_rationale", "risk_category", "review_status"):
            assert key not in serialized
    assert sum(map(len, parts.values())) == len(cases) - 1
    predictions = tmp_path / "predictions.jsonl"
    predictions.write_text("")
    scored = score_saved(target, "held-out", predictions)
    assert scored["agent_routing"]["result_counts"] == {"missing": len(rows)}
    (target / "inputs/held-out.jsonl").write_text("tampered")
    with pytest.raises(ValueError, match="SHA-256"):
        verify(target)


def test_manual_family_link_requires_repartition_and_keeps_preview(workspace, tmp_path):
    store, cases, paths = workspace
    for case in cases:
        store.append(Submission.model_validate(submission(case, annotation=annotation(case))))
    store.append(
        Submission.model_validate(
            submission(
                cases[0],
                "link_families",
                related_family=cases[1].semantic_family_id,
                note="Reviewer recorded the fixture family relationship.",
            )
        )
    )
    before = paths[1].read_bytes()
    directory = tmp_path / "release"
    manifest = freeze_release(store, directory, config.GUIDELINES, guidelines_version="fixture")
    assert manifest["requires_repartition"] and paths[1].read_bytes() == before
    _, parts = verify(directory)
    owners = {case.case_id: split for split, rows in parts.items() for case in rows}
    assert owners[cases[0].case_id] == owners[cases[1].case_id]


def test_reserved_annotation_fields_and_probe_dry_run(monkeypatch, capsys):
    case = generate()[0]
    with pytest.raises(ValueError, match="reserved"):
        input_record(case.model_copy(update={"state": {"expected_label": "leaked"}}))
    settings = Mock(side_effect=AssertionError("Dry-run loaded Azure credentials."))
    client = Mock(side_effect=AssertionError("Dry-run built a provider."))
    monkeypatch.setattr(probe, "AzureDecisionSettings", settings)
    monkeypatch.setattr(probe, "MicrosoftDecisionProvider", client)
    assert probe.main(["--questions", "1", "4", "8"]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "dry_run"
    settings.assert_not_called()
    client.assert_not_called()


def test_published_audit_remains_bound_to_phase3_snapshot():
    data = json.loads(config.AUDIT.read_bytes())
    assert data["candidate_sha256"] == digest(config.CANDIDATES.read_bytes())
    assert data["preview_sha256"] == digest(config.PREVIEW.read_bytes())
    assert data["configuration"]["embeddings"] is None
    assert data["pair_counts"]["cross_partition"] == 13
    assert len(data["issues"]) == 4
    assert Path(config.GUIDELINES).is_file()


def test_cross_partition_audit_requires_documented_disposition(workspace, tmp_path):
    _, cases, paths = workspace
    report = json.loads(paths[2].read_bytes())
    report["issues"] = [
        {
            "id": "fixture-issue",
            "priority": "review",
            "flags": ["cross_partition"],
            "families": [cases[0].semantic_family_id, cases[1].semantic_family_id],
        }
    ]
    paths[2].write_text(json.dumps(report))
    store = ReviewStore(*paths)
    for case in cases:
        store.append(Submission.model_validate(submission(case, annotation=annotation(case))))
    output = tmp_path / "release"
    with pytest.raises(ValueError, match="0 unresolved cases and 1 unresolved audit"):
        freeze_release(store, output, config.GUIDELINES, guidelines_version="fixture")
    assert not output.exists()
    store.append(
        Submission(
            subject="fixture-issue",
            reviewer="fixture-b",
            kind="resolve_issue",
            attest_human=True,
            resolution="distinct",
            note="Similar boilerplate, different facts.",
        )
    )
    assert freeze_release(store, output, config.GUIDELINES, guidelines_version="fixture")


@pytest.mark.parametrize(
    "category", ["routine", "elevated", "high", "insufficient_evidence", "not_applicable"]
)
def test_complementary_risk_preserves_route_and_never_authorizes(workspace, category):
    from azure_agent_decision_lab.authorization import ActionProposal, ActionRule, PolicyEngine

    store, cases, paths = workspace
    case = cases[0]
    client = TestClient(create_app(store))
    assert not paths[-1].exists()
    body = submission(case, annotation=annotation(case, risk_category=category))
    assert client.post("/api/events", json=body).status_code == 201
    snapshot = store.snapshot()
    recorded = snapshot.approved[case.case_id]
    assert recorded.risk_category == category
    assert recorded.risk_rubric_version == "2.0.0"
    assert recorded.expected_label == case.expected_label
    assert recorded.expected_abstention == case.expected_abstention
    assert input_record(recorded) == input_record(case)
    policy = PolicyEngine({"change": ActionRule(privileged=True)})
    proposal = ActionProposal(action="change", parameters={"risk_category": category})
    assert policy.authorize(proposal).status == "require_approval"
    assert PolicyEngine({}).authorize(proposal).status == "deny"


def test_risk_revision_is_bound_to_the_review_and_does_not_add_a_vote(workspace):
    store, cases, paths = workspace
    case = cases[0]
    client = TestClient(create_app(store))
    url = f"/api/cases/{case.case_id}/comparison?reviewer=fixture-a"
    assert client.get(url).status_code == 403
    original = annotation(case, acceptable_labels=["access"])
    assert client.post("/api/events", json=submission(case, annotation=original)).status_code == 201
    prior = paths[-1].read_bytes()
    change = submission(
        case,
        "risk_revision",
        risk_revision={
            "risk_category": "insufficient_evidence",
            "risk_rubric_version": "2.0.0",
            "risk_rationale": "The charge amount and effect are missing.",
            "previous_vote_sha256": client.get(url).json()["previous_vote_sha256"],
        },
    )
    for invalid in [
        {**change, "annotation": original},
        {**change, "attest_human": False},
        {**change, "reviewer": "fixture-b"},
        {**change, "subject": cases[1].case_id},
    ]:
        assert client.post("/api/events", json=invalid).status_code in {409, 422}
    assert paths[-1].read_bytes() == prior
    assert client.post("/api/events", json=change).status_code == 201
    assert client.post("/api/events", json=change).status_code == 409
    assert paths[-1].read_bytes().startswith(prior)
    snapshot = ReviewStore(*paths).snapshot()
    assert len(snapshot.votes) == 1
    assert len(snapshot.events) == 2
    result = client.get(url).json()
    assert result["human"] == {
        **original,
        "risk_category": "insufficient_evidence",
        "risk_rationale": change["risk_revision"]["risk_rationale"],
    }
    assert len(result["risk_history"]) == 2
    assert client.get("/api/export/legacy?reviewer=fixture-a").status_code == 409
    assert "previous_vote_sha256" in client.get("/api/export/csv?reviewer=fixture-a").text


def test_risk_version_required_and_risk_disagreement_is_separate(workspace):
    store, cases, paths = workspace
    client = TestClient(create_app(store))
    case = cases[0]
    for invalid in [{"risk_rationale": "  "}, {"risk_rubric_version": "1.0.0"}]:
        payload = submission(case, annotation=annotation(case, **invalid))
        assert client.post("/api/events", json=payload).status_code == 422
    old = case.model_dump(include=set(Annotation.model_fields))
    assert client.post("/api/events", json=submission(case, annotation=old)).status_code == 409
    assert not paths[-1].exists()
    for alias, category in [("first", "routine"), ("second", "not_applicable")]:
        payload = submission(
            case, reviewer=alias, annotation=annotation(case, risk_category=category)
        )
        assert client.post("/api/events", json=payload).status_code == 201
    snapshot = store.snapshot()
    assert snapshot.status(case.case_id) == "reviewed"
    assert snapshot.risk_differences[case.case_id] == {
        "first": "routine",
        "second": "not_applicable",
    }
