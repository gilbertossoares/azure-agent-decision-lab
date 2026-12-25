from unittest.mock import MagicMock, Mock

import pytest

from azure_agent_decision_lab import cli
from azure_agent_decision_lab.models import DecisionResult, NoulAnswer


@pytest.mark.parametrize("kind", ["noul", "choice", "score", "batch"])
def test_cli_dispatches_examples(kind, monkeypatch, capsys):
    settings = Mock()
    result = DecisionResult(
        answers={"noul": NoulAnswer(type="noul", noul=0.5)},
        model="microsoft-decision-1.1",
        deployment="unit-test",
        latency_ms=0,
    )
    provider_context = MagicMock(spec=cli.MicrosoftDecisionProvider)
    provider = provider_context.__enter__.return_value
    provider.decide.return_value = result
    create_provider = Mock(return_value=provider_context)
    monkeypatch.setattr(cli, "AzureDecisionSettings", Mock(return_value=settings))
    monkeypatch.setattr(cli, "MicrosoftDecisionProvider", create_provider)

    assert cli.main([kind]) == 0
    create_provider.assert_called_once_with(settings)
    expected = {"noul", "choice", "score"} if kind == "batch" else {kind}
    assert provider.decide.call_args.args[0].questions.keys() == expected
    assert '"deployment": "unit-test"' in capsys.readouterr().out


def test_cli_help_does_not_require_azure(monkeypatch, capsys):
    settings = Mock()
    monkeypatch.setattr(cli, "AzureDecisionSettings", settings)

    with pytest.raises(SystemExit) as error:
        cli.main(["--help"])

    assert error.value.code == 0
    settings.assert_not_called()
    assert "{noul,choice,score,batch,image}" in capsys.readouterr().out
