import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--generative-profile",
        choices=("legacy", "economy", "capacity"),
        default="legacy",
        help="Select independently configured Azure OpenAI smoke settings.",
    )
    parser.addoption(
        "--run-generative-azure",
        action="store_true",
        help="Allow the separate Phase 3 Azure OpenAI smoke tests.",
    )
    parser.addoption(
        "--run-azure",
        action="store_true",
        help="Allow live inference on a configured Microsoft Foundry deployment.",
    )


def pytest_collection_modifyitems(config, items):
    opt_ins = {
        "azure": "--run-azure",
        "generative_azure": "--run-generative-azure",
    }
    for item in items:
        for marker, flag in opt_ins.items():
            if item.get_closest_marker(marker) and not config.getoption(flag):
                item.add_marker(pytest.mark.skip(reason=f"Live smoke tests require {flag}."))
