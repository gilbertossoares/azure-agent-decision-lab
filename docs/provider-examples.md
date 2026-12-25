# Direct provider examples

These commands exercise the standalone adapter. For the article experiments, follow the [suite guide](experiments/article-demonstration.md).

## Install

Use Python 3.11 or later. Run the commands from the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

## Configure an existing deployment

In Microsoft Foundry, open the details for a Microsoft-Decision-1.1 deployment. If you need a deployment, select the model in the Foundry model catalog and deploy it manually. Copy the Foundry **resource root endpoint** and the **deployment name** from the deployment details. Your identity needs inference access to the resource. [Microsoft Foundry deployment guide](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)

For local Microsoft Entra authentication, sign in with the Azure CLI and set the following values. The provider uses `DefaultAzureCredential`, which can also use a managed identity in Azure.

```bash
az login
export AZURE_ENDPOINT="https://your-resource.services.ai.azure.com"
export DEPLOYMENT_NAME="your-decision-deployment"
export AZURE_AUTH_MODE="entra"
```

To use an API key, export `AZURE_AUTH_MODE=api_key` and inject `AZURE_API_KEY` from your secret store or shell. The authentication mode is explicit and defaults to Entra. The timeout defaults to 30 seconds per HTTPX operation and can be changed with `AZURE_TIMEOUT_SECONDS`.

[.env.example](../.env.example) lists the settings. The application reads process environment variables. To use a local file, copy the template to `.env`, edit it, and run `set -a; source .env; set +a` in a compatible shell.

## Run examples

Each invocation sends one inference request to the configured deployment. These calls can incur Azure usage charges.

```bash
azure-decision noul
azure-decision choice
azure-decision score
azure-decision batch
azure-decision image --image examples/red-square.png
```

| Example | Result |
| --- | --- |
| `noul` | Probability that the customer reported the issue before. |
| `choice` | Selected team and a probability for each option. |
| `score` | Probability-weighted severity on a zero-based scale, with a probability for each level. |
| `batch` | All three questions in one request against the same ticket. |
| `image` | Probability that the main shape is red, using a local PNG or JPEG in `assets`. |

The CLI prints JSON to standard output and request telemetry to standard error. The payload uses the deployment name, and the result includes both the deployment name and the model returned by the service. Token counts come from the service when available. Latency measures the local call in milliseconds, including authentication, HTTP, and response validation. [Microsoft Foundry API guide](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision#call-the-decision-api)

## Run tests

```bash
python -m pytest tests/unit -q
ruff check .
ruff format --check .
```

The unit suite uses mock transports and credentials. Live smoke tests cover a mixed batch and an image. With the deployment settings above, opt in to live inference explicitly.

```bash
python -m pytest tests/integration --run-azure -q
```

A plain `python -m pytest` skips live tests. The integration tests also skip when the endpoint or deployment is absent. Live tests verify the response contract and avoid assertions about exact probabilities or selected outcomes.
