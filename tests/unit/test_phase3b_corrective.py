import json
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from datasets.phase3b import config
from datasets.phase3b.corrective import bundle
from datasets.phase3b.family_metrics import VariantPair, by_family, paired_macro_family_accuracy
from datasets.phase3b.release import input_record
from datasets.phase3b.revise import RAG_FIELDS
from datasets.phase3b.studio import create_app
from datasets.phase3b.subset import select_subset
from experiments.phase3.dataset import audit_partitions, digest, read_rows, validate
from experiments.phase3.metrics import Prediction, align
from experiments.phase3.schema import Case


@pytest.fixture(scope="module")
def files():
    return config.dataset_files("0.2.0")


@pytest.fixture(scope="module")
def rows(files):
    return read_rows(files.candidates, Case)


def test_old_snapshot_preserved_and_revision_bundle_reproduces():
    assert digest(config.CANDIDATES.read_bytes()) == (
        "1dbd743824ce31ad5c6fae8782714673289abed6789017bbeff32def0e2e4c65"
    )
    assert digest(config.PREVIEW.read_bytes()) == (
        "70f046b0fb7e583f1e72fb410520775db41d6268fc1b8537af12ffbcf051db99"
    )
    assert digest(config.AUDIT.read_bytes()) == (
        "926443d7b5427e77b64535dcbde9c7cb9ab583d41d687d0f3423edcf8ac95d59"
    )
    manifest = json.loads((config.ROOT / "manifests/phase3-preparation.json").read_bytes())
    for name, expected in manifest["sha256"].items():
        path = config.ROOT.parent / name
        assert digest(path.read_bytes()) == expected
    for name, expected in bundle().items():
        assert (config.ROOT / name).read_bytes() == expected


def test_rag_schema_and_labels_separated_from_provider_inputs(rows):
    validate(rows, candidates_only=True)
    rag = [row for row in rows if row.scenario == "adaptive_rag"]
    assert len(rag) == 150
    for case in rag:
        payload = input_record(case)["request"]
        assert tuple(payload["state"]) == RAG_FIELDS
        assert all(value.strip() for value in payload["state"].values())
        assert set(payload) == {"state", "questions"}
        serialized = json.dumps(payload)
        assert all(
            label not in serialized
            for label in (
                "expected_label",
                "annotation_rationale",
                "annotation_provenance",
                "review_status",
                "acceptable_labels",
                "local_material",
            )
        )
    before = {row.case_id: row for row in read_rows(config.CANDIDATES, Case)}
    assert all(row.expected_label == before[row.case_id].expected_label for row in rows)
    assert all(row.semantic_family_id == before[row.case_id].semantic_family_id for row in rows)
    original_noul = before["agent_routing-006-en-US"]
    assert "workspace" in original_noul.state["observation"].lower()
    literal = {
        row.expected_label
        for row in rows
        if row.scenario == "agent_routing" and "workspace" in row.state["observation"].lower()
    }
    assert literal == {"access", "billing", "workspace"}
    by_id = {row.case_id: row for row in rag}
    assert by_id["adaptive_rag-014-en-US"].expected_label == "answer"
    assert by_id["adaptive_rag-014-pt-BR"].expected_label == "retrieve"
    assert by_id["adaptive_rag-055-pt-BR"].abstention_reason == "unresolved_conflict"


def test_subset_is_deterministic_and_keeps_original_family_partitions(rows, files):
    raw = files.preview.read_bytes()
    preview = json.loads(raw)
    original = json.loads(config.PREVIEW.read_bytes())
    assert preview["assignments"] == original["assignments"]
    membership = {key: split for split, ids in preview["assignments"].items() for key in ids}
    arguments = {
        "candidate_sha256": digest(files.candidates.read_bytes()),
        "preview_sha256": digest(raw),
    }
    subset = select_subset(rows[::-1], membership, **arguments)
    assert subset == json.loads(files.subset.read_bytes())
    lookup = {case.case_id: case for case in rows}
    parts = {split: [lookup[key] for key in ids] for split, ids in subset["assignments"].items()}
    audit_partitions(parts)
    assert list(map(len, parts.values())) == [120, 60, 60]
    assert subset["coverage"]["families"] == 80
    for part, items in parts.items():
        assert all(membership[item.case_id] == part for item in items)
    selected = [item for items in parts.values() for item in items]
    assert len({row.difficulty for row in selected}) == 6
    assert set(Counter(row.scenario for row in selected).values()) == {60}
    assert sum(row.language == "en-US" for row in selected) in range(115, 126)


def test_comparison_documents_correlation_and_all_historical_pairs(files):
    comparison = json.loads((config.ROOT / "audits/comparison-v0.2.0.json").read_bytes())
    assert comparison["changed_case_content"] == 154
    orig = comparison["v0.1.0"]["quality"]["scenarios"]["adaptive_rag"]
    assert orig["presence_by_field"]["local_material"]["exclusive_class"] == "answer"
    new = comparison["0.2.0"]["quality"]["scenarios"]["adaptive_rag"]
    assert len(new["field_layouts"]) == 1
    assert all(info["exclusive_class"] is None for info in new["presence_by_field"].values())
    historical = json.loads((config.ROOT / "audits/historical-similarity-v0.2.0.json").read_bytes())
    assert len(historical["issues"]) == 4
    assert sum(len(issue["pairs"]) for issue in historical["issues"]) == 13
    for issue in historical["issues"]:
        assert issue["status"] == "pending_human_review"
        for pair in issue["pairs"]:
            assert pair["left"]["partition"] != pair["right"]["partition"]
            assert {"state", "candidate_label", "case_id", "family"} <= pair["right"].keys()
    audit = json.loads(files.audit.read_bytes())
    assert sum(issue.get("historical_pair_count", 0) for issue in audit["issues"]) == 13


def test_studio_subset_filters_and_no_automatic_review(monkeypatch, tmp_path):
    journal = tmp_path / "corrective-review.jsonl"
    monkeypatch.setenv("PHASE3B_CANDIDATE_VERSION", "0.2.0")
    monkeypatch.setenv("PHASE3B_JOURNAL", str(journal))
    client = TestClient(create_app())
    progress = client.get("/api/progress").json()
    assert progress["candidate_version"] == "0.2.0"
    assert progress["status"] == {"candidate": 600}
    assert progress["families_complete"] == 0
    assert progress["subset_cases"] == 240
    all_rows = client.get("/api/cases").json()["rows"]
    selected = client.get("/api/cases?scope=subset").json()["rows"]
    assert len(all_rows) == 600 and len(selected) == 240
    assert len(client.get("/api/cases?scope=subset&scenario=adaptive_rag").json()["rows"]) == 60
    case_id = selected[0]["case_id"]
    assert client.get(f"/api/cases/{case_id}/comparison?reviewer=test").status_code == 403
    assert "expected_label" not in client.get(f"/api/cases/{case_id}").json()
    assert sum(issue["historical_pair_count"] for issue in client.get("/api/issues").json()) == 13
    assert not journal.exists()


def test_family_summary_and_bootstrap_distinguish_records_and_clusters(rows):
    lookup = {row.case_id: row for row in rows}
    chosen = [
        lookup[f"adaptive_rag-{index:03d}-{language}"]
        for index, language in (
            (1, "en-US"),
            (1, "pt-BR"),
            (14, "en-US"),
            (14, "pt-BR"),
            (2, "en-US"),
        )
    ]
    predictions = [
        Prediction(case_id=row.case_id, status="answered", label=row.expected_label)
        for row in chosen[:-1]
    ]
    candidate = align(chosen, predictions)
    baseline = align(chosen, [])
    summary = by_family(
        candidate,
        (
            VariantPair(chosen[0].case_id, chosen[1].case_id, "invariant"),
            VariantPair(chosen[2].case_id, chosen[3].case_id, "contrast"),
        ),
    )
    assert summary["record_accuracy"] == 0.8
    assert summary["macro_family_accuracy"] == pytest.approx(2 / 3)
    assert summary["variant_pairs"]["invariant"]["same_decision_rate"] == 1
    assert summary["variant_pairs"]["contrast"]["correct_change_rate"] == 1
    assert summary["performance_by_family_size"]["1"]["macro_accuracy"] == 0
    interval = paired_macro_family_accuracy(candidate, baseline, draws=200, seed=317)
    assert interval == paired_macro_family_accuracy(candidate, baseline, draws=200, seed=317)
    assert interval["families"] == 3 and interval["valid_draws"] == 200
    with pytest.raises(ValueError, match="label sets"):
        by_family(candidate, (VariantPair(chosen[2].case_id, chosen[3].case_id, "invariant"),))
