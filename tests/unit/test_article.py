"""Local fixtures only. Intercept every inference transport before creating any client."""

import json
from collections import Counter

import httpx
import pytest

from experiments.article.__main__ import main
from experiments.article.cases import batch, comparison
from experiments.article.runner import plan


@pytest.fixture
def intercepted(monkeypatch, tmp_path):
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl"))
    for name in ("decision", "economy", "capacity"):
        prefix = "AZURE_" if name == "decision" else f"PHASE3B_OPENAI_{name.upper()}_"
        monkeypatch.setenv(prefix + "ENDPOINT", "https://fixture.invalid")
        monkeypatch.setenv("DEPLOYMENT_NAME" if name == "decision" else prefix + "DEPLOYMENT", name)
        monkeypatch.setenv(prefix + "AUTH_MODE", "api_key")
        monkeypatch.setenv(prefix + "API_KEY", "secret-fixture")
        monkeypatch.delenv(prefix + "EXPECTED_MODEL_ID", raising=False)
        for field, value in [("INPUT_USD", "1"), ("OUTPUT_USD", "2"), ("PRICE_SOURCE", "fixture")]:
            monkeypatch.setenv(f"ARTICLE_{name.upper()}_{field}", value)
    requests = []

    def fake(self, request):
        payload = json.loads(request.content)
        requests.append(payload)
        if payload["model"] != "decision":
            names = json.loads(payload["messages"][1]["content"])["questions"]
            labels = {key: next(iter(q["criteria"])) for key, q in names.items()}
            if len(requests) == 7:
                labels = {"decision": "invalid"}
            return httpx.Response(
                200,
                json={
                    "model": payload["model"],
                    "choices": [
                        {"finish_reason": "stop", "message": {"content": json.dumps(labels)}}
                    ],
                    "usage": {"prompt_tokens": 9, "completion_tokens": 3},
                },
            )
        answers = {}
        for name, q in payload["questions"].items():
            if q["type"] == "score":
                answers[name] = {
                    "type": "score",
                    "score": 1.2,
                    "probabilities": {"0": 0.0, "1": 0.8, "2": 0.2, "3": 0.0},
                }
                continue
            options = list(q["criteria"])
            probabilities = {key: 0.0 for key in options}
            probabilities[options[0]] = 0.6 if name == "context" else 1.0
            probabilities[options[1]] = 1 - probabilities[options[0]]
            answers[name] = {"type": "choice", "choice": options[0], "probabilities": probabilities}
        return httpx.Response(
            200,
            json={
                "model": "microsoft-decision-1.1",
                "answers": answers,
                "usage": {"input_tokens": 11, "output_tokens": 2},
            },
        )

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", fake)
    return requests


def test_article_plan_is_offline_matched_and_bounded(intercepted, tmp_path):
    main(["dry-run"])
    for command in ["a", "b", "c", "validate"]:
        with pytest.raises(SystemExit):
            main([command, "--output", str(tmp_path / command)])
    with pytest.raises(SystemExit):
        main(["b", "--live", "--max-requests", "95", "--output", str(tmp_path / "b")])
    assert not intercepted
    assert [sum(x["calls"] for x in plan(k, 1).values()) for k in ("a", "b", "c")] == [134, 96, 26]
    jobs = list(comparison(0))
    assert Counter(j.scenario for j in jobs if j.mode == "decision") == {
        "incident_priority": 10,
        "agent_routing": 10,
        "tool_gate": 10,
        "adaptive_rag": 10,
    }
    assert len({j.request.state for j in jobs}) == 40
    for job in jobs:
        if job.mode == "native_score":
            continue
        assert job.expected["decision"] in job.request.questions["decision"].criteria
        assert sum(j.request == job.request for j in jobs) == 3
    assert batch(128, 2, 0)[0].state == batch(128, 8, 0)[0].state
    assert batch(512, 4, 0) != batch(512, 4, 1)


def test_article_run_and_report_with_local_transports(intercepted, tmp_path):
    for name in "abc":
        intercepted.clear()
        main([name, "--live", "--output", str(tmp_path / name)])
        folder = tmp_path / name
        manifest = json.loads((folder / "manifest.json").read_text())
        assert manifest["http_calls_including_validation"] == len(intercepted)
        assert "secret-fixture" not in (folder / "manifest.json").read_text()
        summary = json.loads((folder / "summary.json").read_text())
        if name == "a":
            assert summary["metrics"]["economy"]["decisions"] == 40
            assert summary["metrics"]["native_score"]["decisions"] == 10
            assert (
                sum(summary["metrics"][m]["invalid_responses"] for m in ("economy", "capacity"))
                == 1
            )
        if name == "b":
            assert len(summary["vs_sequential"]) == 18
            assert summary["metrics"]["grouped"]["http_calls"] == 9
            assert summary["metrics"]["parallel"]["http_calls"] == 42
            assert all(x["mean_total_variation"] == 0 for x in summary["vs_sequential"])
        if name == "c":
            assert summary["metrics"]["hybrid"]["fallback_rate"] == 1
            assert summary["metrics"]["hybrid"]["policy_violations"] == 0
            rows = [json.loads(x) for x in (folder / "events.jsonl").read_text().splitlines()]
            assert all(r["fallback"] == ["context"] for r in rows if r["mode"] == "hybrid")
            assert all(
                not r["simulation"]["simulated"]
                for r in rows
                if r["simulation"]["expected_policy"] != "allow"
            )
    pytest.importorskip("matplotlib")
    output = tmp_path / "results"
    main(["report", *[str(tmp_path / x) for x in "abc"], "--output", str(output)])
    assert (output / "report.md").is_file()
    assert len(list(output.glob("*.png"))) == 3


def test_probe_stops_before_measurements(intercepted, tmp_path):
    with pytest.raises(SystemExit):
        main(["b", "--live", "--max-tokens", "1", "--output", str(tmp_path / "probe")])
    assert len(intercepted) == 1
    assert not (tmp_path / "probe/events.jsonl").exists()
