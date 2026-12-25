import json
from contextlib import nullcontext
from threading import Barrier, Lock
from unittest.mock import Mock

import pytest

from azure_agent_decision_lab.config import AzureDecisionSettings
from azure_agent_decision_lab.errors import DecisionHTTPError
from azure_agent_decision_lab.models import (
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionResult,
    NoulAnswer,
    NoulQuestion,
    ScoreAnswer,
    TokenUsage,
)
from experiments.phase1b.analysis.metrics import summarize
from experiments.phase1b.analysis.summarize import main as analyze
from experiments.phase1b.plan import DEFAULT_CONFIG, Profile, build_plan
from experiments.phase1b.runners import execution, run
from experiments.phase1b.runners.execution import Execution, normalize_answer
from experiments.phase1b.runners.journal import Journal, read_events


@pytest.fixture
def profile():
    return Profile.model_validate_json(DEFAULT_CONFIG.read_bytes())


def mock_result(request):
    answers = {}
    for name, question in request.questions.items():
        if isinstance(question, ChoiceQuestion):
            choice = next(iter(question.criteria))
            answers[name] = ChoiceAnswer(
                type="choice",
                choice=choice,
                probabilities={label: float(label == choice) for label in question.criteria},
            )
        elif isinstance(question, NoulQuestion):
            answers[name] = NoulAnswer(type="noul", noul=0.8)
        else:
            answers[name] = ScoreAnswer(
                type="score",
                score=0.0,
                probabilities={str(i): float(i == 0) for i in range(len(question.criteria))},
            )
    return DecisionResult(
        model="mock-model",
        deployment="mock-deployment",
        answers=answers,
        usage=TokenUsage(input_tokens=20, output_tokens=0),
        latency_ms=10,
    )


def test_normalization_uses_original_option_ids_and_preserves_values():
    answer = ChoiceAnswer(
        type="choice", choice="technical", probabilities={"technical": 0.8, "billing": 0.2}
    )
    normalized = normalize_answer(answer)
    assert normalized == {
        "question_type": "choice",
        "prediction": "technical",
        "probability_distribution": {"billing": 0.2, "technical": 0.8},
    }
    assert list(normalized["probability_distribution"]) == ["billing", "technical"]
    assert "probability_distribution" not in normalize_answer(NoulAnswer(type="noul", noul=0.4))


@pytest.mark.parametrize("final_status", ["ok", "error"])
def test_rate_limit_retries_once_and_records_attempts(profile, tmp_path, monkeypatch, final_status):
    job = build_plan(profile, ("EXP-002",)).jobs[0]
    second = mock_result(job.request) if final_status == "ok" else DecisionHTTPError(429)
    provider = Mock()
    provider.decide.side_effect = [DecisionHTTPError(429), second]
    wait = Mock()
    monkeypatch.setattr(execution, "sleep", wait)
    events_path = tmp_path / "events.jsonl"
    journal = Journal(events_path, max_requests=2)

    Execution(provider, journal, profile, run_id="test", deployment="mock-deployment").call(job)

    rows = list(read_events(events_path))
    assert [row["status"] for row in rows] == ["started", "retryable", "started", final_status]
    assert rows[1]["error_category"] == "rate_limited"
    assert rows[1]["http_status"] == 429
    assert rows[-1]["attempt_count"] == 2
    assert all(row["timestamp_utc"].endswith("+00:00") for row in rows)
    assert journal.attempts == 2
    wait.assert_called_once_with(2.0)


def test_journal_enforces_cumulative_budget_and_repairs_torn_record(tmp_path):
    path = tmp_path / "events.jsonl"
    journal = Journal(path, max_requests=1)
    journal.start({"event": "request", "job_id": "one"})
    with path.open("ab") as handle:
        handle.write(b'{"torn":')
    with pytest.raises(ValueError, match="interrupted write"):
        list(read_events(path))

    resumed = Journal(path, max_requests=1)
    assert resumed.attempts == 1
    assert len(list(read_events(path))) == 1
    with pytest.raises(ValueError, match="limit"):
        resumed.start({"event": "request", "job_id": "two"})


def test_resume_never_replays_completed_or_unknown_attempts(monkeypatch, tmp_path):
    profile = Profile.model_validate_json(DEFAULT_CONFIG.read_bytes())
    config = tmp_path / "profile.json"
    config.write_text(profile.model_dump_json())
    settings = AzureDecisionSettings(
        endpoint="https://example.test",
        deployment="mock-deployment",
        auth_mode="api_key",
        api_key="mock-secret",
    )
    provider = Mock()
    first_job = build_plan(profile, ("EXP-002",)).jobs[0]
    provider.decide.side_effect = [mock_result(first_job.request), KeyboardInterrupt]
    create_provider = Mock(return_value=nullcontext(provider))
    monkeypatch.setattr(run, "AzureDecisionSettings", lambda: settings)
    monkeypatch.setattr(run, "MicrosoftDecisionProvider", create_provider)
    args = [
        "--live",
        "--run-id",
        "mock-only",
        "--experiment",
        "EXP-002",
        "--config",
        str(config),
        "--output-dir",
        str(tmp_path),
    ]
    with pytest.raises(KeyboardInterrupt):
        run.main(args)
    assert provider.decide.call_count == 2

    provider.decide.reset_mock(side_effect=True)
    provider.decide.side_effect = mock_result
    assert run.main([*args, "--resume"]) == 1
    assert provider.decide.call_count == 1
    directory = tmp_path / "mock-only"
    journal_path = directory / "events.jsonl"
    events = list(read_events(journal_path))
    assert [row["status"] for row in events] == [
        "started",
        "ok",
        "started",
        "interrupted",
        "started",
        "ok",
    ]
    assert events[3]["error_category"] == "outcome_unknown"
    assert run.main([*args, "--resume"]) == 1
    assert provider.decide.call_count == 1
    assert analyze([str(directory)]) == 0
    manifest = json.loads((directory / "manifest.json").read_text())
    summary = json.loads((directory / "summary.json").read_text())
    assert summary["attempt_count"] == 3
    assert not summary["estimate_covers_all_attempts"]
    assert summary["experiments"]["EXP-002"]["agreement_rate"] == 1
    raw = "\n".join(path.read_text() for path in directory.glob("*.json*"))
    assert settings.endpoint not in raw
    assert "mock-secret" not in raw
    assert first_job.request.state not in raw
    assert manifest["deployment"] == "mock-deployment"


def test_parallel_group_limits_concurrency(profile, tmp_path):
    group = next(group for group in build_plan(profile).groups if group.mode == "parallel")
    barrier = Barrier(2, timeout=4)
    lock = Lock()
    started = active = peak = 0

    def decide(request):
        nonlocal started, active, peak
        with lock:
            started += 1
            active += 1
            peak = max(active, peak)
            wait = started <= 2
        if wait:
            barrier.wait()
        with lock:
            active -= 1
        return mock_result(request)

    provider = Mock()
    provider.decide.side_effect = decide
    journal = Journal(tmp_path / "events.jsonl", max_requests=3)
    Execution(provider, journal, profile, run_id="test", deployment="mock-deployment").group(group)
    assert peak == 2
    assert started == 3
    assert journal.groups[group.id]["status"] == "ok"


def test_resumed_group_skips_completed_call_and_omits_wall_time(profile, tmp_path):
    group = next(group for group in build_plan(profile).groups if group.mode == "sequential")
    path = tmp_path / "events.jsonl"
    provider = Mock()
    provider.decide.side_effect = mock_result
    journal = Journal(path, max_requests=3)
    Execution(provider, journal, profile, run_id="test", deployment="mock-deployment").call(
        group.jobs[0]
    )

    provider.decide.reset_mock()
    resumed = Journal(path, max_requests=3)
    Execution(provider, resumed, profile, run_id="test", deployment="mock-deployment").group(group)

    assert provider.decide.call_count == 2
    assert resumed.groups[group.id]["status"] == "ok"
    assert resumed.groups[group.id]["latency_ms"] is None


def test_full_mock_run_produces_aggregates(profile, tmp_path):
    plan = build_plan(profile)
    journal = Journal(tmp_path / "events.jsonl", max_requests=profile.max_requests)
    provider = Mock()
    provider.decide.side_effect = mock_result
    summary = Execution(
        provider, journal, profile, run_id="mock", deployment="mock-deployment"
    ).execute(plan)
    assert summary == {"run_id": "mock", "status_counts": {"ok": 47}, "attempted_requests": 47}
    aggregate = summarize(
        {
            "run_id": "mock",
            "profile": profile.model_dump(mode="json"),
            "plan": {"planned_requests": len(plan.jobs), "experiment_requests": plan.counts()},
        },
        list(read_events(journal.path)),
    )
    assert aggregate["input_tokens"] == 47 * 20
    assert aggregate["estimated_cost_usd"] == pytest.approx(47 * 20 * 0.042 / 1_000_000)
    exp6 = aggregate["experiments"]["EXP-006"]
    assert exp6["by_mode"]["parallel"]["attempt_count"] == 9
    assert exp6["by_mode"]["batch"]["attempt_count"] == 3
    assert exp6["paired_agreement"]["sequential"]["compared_pairs"] == 9
    delta = exp6["paired_differences"]["batch_minus_parallel"][0]
    assert delta["planned_calls"] == -2
    assert delta["input_tokens"] == -40
    assert delta["estimated_cost_usd"] == pytest.approx(-40 * 0.042 / 1_000_000)
