import json
from unittest.mock import Mock

import pytest

from experiments.phase1b.plan import DEFAULT_CONFIG, Profile, build_plan, permuted_criteria
from experiments.phase1b.runners import run


def test_reproducible_permutations_preserve_labels_and_descriptions():
    original = {"billing": "charges", "technical": "bugs", "account": "sign-in"}
    permuted = permuted_criteria(original, count=5, seed=1729)
    assert permuted == permuted_criteria(original, count=5, seed=1729)
    assert len({tuple(options) for options in permuted}) == 5
    assert all(options == original and list(options) != list(original) for options in permuted)


def test_minimum_plan_builds_all_arms_and_rotates_modes():
    profile = Profile.model_validate_json(DEFAULT_CONFIG.read_bytes())
    plan = build_plan(profile)
    assert plan.counts() == {
        "EXP-001": 8,
        "EXP-002": 3,
        "EXP-003": 3,
        "EXP-004": 4,
        "EXP-005": 8,
        "EXP-006": 21,
    }
    assert len({job.id for job in plan.jobs}) == len(plan.jobs) == 47
    assert len({job.case_id for job in plan.jobs}) == 8
    repeats = [job for job in plan.jobs if job.experiment_id == "EXP-002"]
    assert len({job.request_hash for job in repeats}) == 1
    orders = [job for job in plan.jobs if job.experiment_id == "EXP-003"]
    assert len({job.request_hash for job in orders}) == 3
    image_jobs = [job for job in plan.jobs if job.request.assets]
    assert {job.variant for job in image_jobs} == {
        "png_learn",
        "png_blog",
        "jpeg_learn",
        "jpeg_blog",
    }
    for mode in ("batch", "parallel", "sequential"):
        assert {group.position for group in plan.groups if group.mode == mode} == {1, 2, 3}
    for group in plan.groups:
        assert len(group.jobs) == (1 if group.mode == "batch" else 3)
        assert all(job.request.state == group.jobs[0].request.state for job in group.jobs)


@pytest.mark.parametrize("flags", [[], ["--dry-run"]])
def test_dry_run_never_loads_credentials_or_writes_results(monkeypatch, tmp_path, capsys, flags):
    settings = Mock(side_effect=AssertionError("Dry-run loaded Azure settings"))
    provider = Mock(side_effect=AssertionError("Dry-run created an Azure client"))
    monkeypatch.setattr(run, "AzureDecisionSettings", settings)
    monkeypatch.setattr(run, "MicrosoftDecisionProvider", provider)
    output = tmp_path / "unused"
    assert run.main([*flags, "--output-dir", str(output)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "dry-run"
    assert result["planned_requests"] == 47
    assert result["maximum_planned_attempts"] == 94
    assert result["estimated_cost_usd"] is None
    assert not output.exists()
    settings.assert_not_called()
    provider.assert_not_called()


def test_hard_limit_checked_before_azure_settings(monkeypatch, tmp_path, capsys):
    profile = json.loads(DEFAULT_CONFIG.read_text())
    profile["max_requests"] = 93
    path = tmp_path / "config.json"
    path.write_text(json.dumps(profile))
    settings = Mock(side_effect=AssertionError("Loaded Azure settings despite the cap"))
    monkeypatch.setattr(run, "AzureDecisionSettings", settings)
    output = tmp_path / "unused"
    assert (
        run.main(
            ["--live", "--run-id", "unit-test", "--config", str(path), "--output-dir", str(output)]
        )
        == 2
    )
    assert "above max_requests" in capsys.readouterr().err
    assert not output.exists()
    settings.assert_not_called()
