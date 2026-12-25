import json
from collections import Counter

import httpx
from fastapi.testclient import TestClient

from datasets.phase3b import config
from datasets.phase3b.audit import assignments_for
from datasets.phase3b.readiness import bundle
from datasets.phase3b.studio import create_app
from experiments.phase3.dataset import audit_partitions, digest, read_rows
from experiments.phase3.schema import Annotation, Case


def _artifact(path):
    return json.loads((config.ROOT / path).read_bytes())


def test_readiness_is_reproducible_from_candidates_offline(monkeypatch):
    def unexpected_network(*args, **kwargs):
        raise AssertionError("Readiness must use local candidate files only.")

    monkeypatch.setattr(httpx.Client, "send", unexpected_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", unexpected_network)
    generated = bundle()
    for name in (
        "partitions/readiness-preview-v0.2.0.json",
        "partitions/readiness-subset-v0.2.0.json",
        "partitions/readiness-review-queue-v0.2.0.json",
    ):
        assert generated[name] == (config.ROOT / name).read_bytes()


def test_readiness_preserves_sources_and_families_and_improves_evaluation_coverage():
    manifest = _artifact("manifests/phase3b-readiness-v0.2.0.json")
    for name, checksum in manifest["source_sha256"].items() | manifest["files_sha256"].items():
        assert digest((config.ROOT / name).read_bytes()) == checksum
    corrective = _artifact("manifests/phase3b-corrective-v0.2.0.json")
    for name, checksum in corrective["source_sha256"].items() | corrective["files_sha256"].items():
        assert digest((config.ROOT / name).read_bytes()) == checksum
    assert manifest["status"] == "candidate_planning_only"
    assert manifest["human_reviews_created"] == 0

    files = config.dataset_files("0.2.0")
    candidates = read_rows(files.candidates, Case)
    preview = _artifact("partitions/readiness-preview-v0.2.0.json")
    owners = assignments_for(candidates, preview, digest(files.candidates.read_bytes()))
    parts = {
        part: [row for row in candidates if owners[row.case_id] == part]
        for part in preview["assignments"]
    }
    audit_partitions(parts)
    assert len(owners) == len(candidates) == 600
    subset = _artifact("partitions/readiness-subset-v0.2.0.json")
    by_id = {case.case_id: case for case in candidates}
    by_split = subset["assignments"]
    selected = [by_id[key] for keys in by_split.values() for key in keys]
    assert len(selected) == len({row.case_id for row in selected}) == 240
    assert len({row.semantic_family_id for row in selected}) == 80
    assert set(Counter(row.scenario for row in selected).values()) == {60}
    assert all(owners[key] == part for part, keys in by_split.items() for key in keys)
    comparison = _artifact("audits/readiness-comparison-v0.2.0.json")
    for part in ("calibration", "held-out"):
        before = comparison["subset_before"][part]
        after = comparison["subset_after"][part]
        assert after["proposed_abstentions"] > before["proposed_abstentions"]
        assert after["risk_positive_tool_gate"] > before["risk_positive_tool_gate"]
    for rows in parts.values():
        assert {row.difficulty for row in rows} >= {"ambiguous", "insufficient", "out_of_domain"}
        assert {row.language for row in rows} == {"en-US", "pt-BR"}


def test_studio_readiness_pilot_is_ordered_blind_and_does_not_create_reviews(monkeypatch, tmp_path):
    monkeypatch.setenv("PHASE3B_CANDIDATE_VERSION", "0.2.0")
    monkeypatch.setenv("PHASE3B_REVIEW_PLAN", "readiness")
    journal = tmp_path / "private-events.jsonl"
    monkeypatch.setenv("PHASE3B_JOURNAL", str(journal))
    monkeypatch.delenv("PHASE3B_AUDIT", raising=False)
    client = TestClient(create_app())
    pilot = _artifact("partitions/readiness-review-queue-v0.2.0.json")
    rows = client.get("/api/cases?scope=pilot").json()["rows"]
    assert [row["case_id"] for row in rows] == pilot["case_ids"]
    assert Counter(row["scenario"] for row in rows) == {
        "adaptive_rag": 5,
        "agent_routing": 5,
        "incident_priority": 5,
        "tool_gate": 5,
    }
    assert len(client.get("/api/cases?scope=subset").json()["rows"]) == 240
    assert client.get("/api/progress?scope=pilot").json()["status"] == {"candidate": 20}
    issues = client.get("/api/issues").json()
    historical = [issue for issue in issues if issue["historical_pair_count"]]
    assert len(historical) == 4
    assert not any(issue["resolved"] for issue in historical)
    for row in rows:
        detail = f"/api/cases/{row['case_id']}"
        assert set(client.get(detail).json()) == {
            "case_id",
            "family",
            "scenario",
            "language",
            "state",
            "question",
            "available_options",
        }
        assert client.get(f"{detail}/comparison?reviewer=independent").status_code == 403
    assert not journal.exists()


def test_similarity_ablation_controls_pair_population_and_preserves_history():
    audit = _artifact("audits/readiness-similarity-v0.2.0.json")
    counts = audit["original_audit_cross_partition_counts"]
    assert [sum(counts[version].values()) for version in ("0.1.0", "0.2.0")] == [13, 240]
    assert counts["0.2.0"]["adaptive_rag"] == 236
    values = audit["channels"]["state_values"]
    for version in ("0.1.0", "0.2.0"):
        rag = values[version]["scenarios"]["adaptive_rag"]
        assert sum(rag["histogram"]) == rag["eligible_pairs"] == 3598
        assert rag["at_least_0_88"] == 0
    assert len(audit["prioritized_pairs"]) == 40
    assert len(audit["open_historical_issue_ids"]) == 4


def _legacy_fixture(tmp_path):
    archive = config.ROOT / "reviewed/exports/phase3b-human-off-pilot-events.jsonl"
    if archive.exists():
        original = archive.read_bytes()
        assert (
            digest(original) == "7588fb921b11d94f9dbfba10e99e5e6cd8a89406b4195ac5ab32feabe2c6e7e4"
        )
        return archive

    # Public checkouts have no reviewer data. Reproduce only the queue membership
    # and legacy schema in pytest's temporary directory using synthetic candidates.
    cases = read_rows(config.dataset_files("0.2.0").candidates, Case)
    fixture = tmp_path / "synthetic-legacy.jsonl"
    with fixture.open("w", encoding="utf-8") as output:
        for case in sorted(cases, key=lambda row: row.case_id):
            if case.scenario != "agent_routing" or case.language != "pt-BR":
                continue
            if case.case_id > "agent_routing-020-pt-BR":
                break
            event = {
                "subject": case.case_id,
                "reviewer": "test-fixture",
                "kind": "review",
                "attest_human": True,
                "annotation": case.model_dump(include=set(Annotation.model_fields)),
                "note": "Synthetic test fixture only",
                "evidence": case.evidence,
                "timestamp_utc": "2000-01-01T00:00:00Z",
                "source_sha256": digest(case.model_dump_json().encode()),
            }
            print(json.dumps(event), file=output)
    return fixture


def test_scoped_progress_resume_and_save_preserve_prior_events(monkeypatch, tmp_path):
    original = _legacy_fixture(tmp_path).read_bytes()
    assert len(original.splitlines()) == 20
    journal = tmp_path / "fixture.jsonl"
    journal.write_bytes(original)
    monkeypatch.setenv("PHASE3B_JOURNAL", str(journal))
    monkeypatch.setenv("PHASE3B_CANDIDATE_VERSION", "0.2.0")
    monkeypatch.delenv("PHASE3B_AUDIT", raising=False)
    monkeypatch.setenv("PHASE3B_REVIEW_PLAN", "original")
    assert TestClient(create_app()).get("/?scope=pilot").status_code == 409
    monkeypatch.setenv("PHASE3B_REVIEW_PLAN", "readiness")
    client = TestClient(create_app())
    assert 'data-scope="pilot"' in client.get("/?scope=pilot").text
    assert client.get("/?scope=unknown").status_code == 422
    for scope, total, reviewed in [("all", 600, 20), ("subset", 240, 8), ("pilot", 20, 0)]:
        counts = client.get(f"/api/progress?scope={scope}").json()
        assert counts["total"] == total
        assert counts["status"].get("reviewed", 0) == reviewed
    pilot = _artifact("partitions/readiness-review-queue-v0.2.0.json")["case_ids"]
    for issue in client.get("/api/issues?scope=pilot").json():
        assert set(issue["examples"]) <= set(pilot)
    for row in client.get("/api/cases?scope=pilot&language=pt-BR").json()["rows"]:
        assert row["case_id"] in pilot and row["language"] == "pt-BR"
    outside = "agent_routing-001-pt-BR"
    assert client.get(f"/api/cases/{outside}?scope=pilot").status_code == 404
    assert (
        client.get(f"/api/cases/{outside}/comparison?scope=pilot&reviewer=test").status_code == 404
    )
    case = next(
        row
        for row in read_rows(config.dataset_files("0.2.0").candidates, Case)
        if row.case_id == pilot[0]
    )
    payload = {
        "subject": outside,
        "reviewer": "test",
        "kind": "review",
        "attest_human": True,
        "annotation": {
            **case.model_dump(include=set(Annotation.model_fields)),
            "risk_rationale": "Fixture risk evidence.",
            "risk_rubric_version": "2.0.0",
        },
    }
    assert client.post("/api/events?scope=pilot", json=payload).status_code == 404
    assert journal.read_bytes() == original
    payload["subject"] = case.case_id
    saved = client.post("/api/events?scope=pilot", json=payload)
    assert saved.status_code == 201
    assert saved.json()["scope"] == "pilot"
    assert saved.json()["status"] == {"reviewed": 1, "candidate": 19}
    resumed = client.get("/api/progress?scope=pilot&reviewer=test").json()
    assert resumed["resume"] == pilot[0]
    assert resumed["by_scenario"][case.scenario] == {"candidate": 4, "reviewed": 1}
    assert len(resumed["by_scenario"]) == 4
    assert journal.read_bytes().startswith(original)
    assert len(journal.read_bytes().splitlines()) == len(original.splitlines()) + 1


def test_original_journal_risk_revision_in_isolated_copy(tmp_path, monkeypatch):
    source = _legacy_fixture(tmp_path)
    original = source.read_bytes()
    journal = tmp_path / "copy.jsonl"
    journal.write_bytes(original)
    monkeypatch.setenv("PHASE3B_JOURNAL", str(journal))
    monkeypatch.setenv("PHASE3B_CANDIDATE_VERSION", "0.2.0")
    monkeypatch.setenv("PHASE3B_REVIEW_PLAN", "readiness")
    monkeypatch.delenv("PHASE3B_AUDIT", raising=False)
    client = TestClient(create_app())
    event = json.loads(original.splitlines()[0])
    url = f"/api/cases/{event['subject']}/comparison?reviewer={event['reviewer']}"
    before = client.get(url).json()
    assert before["risk_history"][0]["rubric"] == "legacy-unversioned"
    assert journal.read_bytes() == original
    response = client.post(
        "/api/events",
        json={
            "kind": "risk_revision",
            "attest_human": True,
            "subject": event["subject"],
            "reviewer": event["reviewer"],
            "risk_revision": {
                "risk_category": "insufficient_evidence",
                "risk_rationale": "Test fixture only. No amount given.",
                "risk_rubric_version": "2.0.0",
                "previous_vote_sha256": before["previous_vote_sha256"],
            },
        },
    )
    assert response.status_code == 201
    assert response.json()["status"]["reviewed"] == 20
    after = client.get(url).json()
    assert after["risk_history"][0] == before["risk_history"][0]
    assert after["risk_history"][1]["rubric"] == "2.0.0"
    assert after["human"]["expected_label"] == before["human"]["expected_label"]
    assert journal.read_bytes().startswith(original)
    assert source.read_bytes() == original
