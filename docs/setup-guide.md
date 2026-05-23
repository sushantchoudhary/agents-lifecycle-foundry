# Setup Guide

This guide walks through provisioning the infrastructure and configuring GitHub / Azure DevOps for the first time.

## Prerequisites

| Tool | Install |
|------|---------|
| Azure CLI ≥ 2.57 | `winget install Microsoft.AzureCLI` or [docs](https://learn.microsoft.com/cli/azure/install-azure-cli) |
| Azure Developer CLI | `winget install Microsoft.Azd` or [docs](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) |
| Docker Desktop ≥ 24 | [docker.com/get-started](https://www.docker.com/get-started/) |
| Python ≥ 3.11 | [python.org](https://www.python.org/downloads/) |
| Git | [git-scm.com](https://git-scm.com/downloads) |

---

## 1. Clone and install

```bash
git clone https://github.com/your-org/foundry-agents-lifecycle
cd foundry-agents-lifecycle
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

---

## 2. Provision infrastructure with `azd`

`azd` reads `infra/main.bicep` and creates all three Foundry project environments plus the shared ACR.

```bash
azd auth login
azd env new foundry-agents       # Create a new azd environment
azd env set AZURE_LOCATION australiaeast
azd up                           # Provision all resources (~10 min)
```

After `azd up` completes, note the outputs:

```
Outputs:
  devProjectEndpoint  = https://proj-foundryagent-dev.api.azureml.ms
  testProjectEndpoint = https://proj-foundryagent-test.api.azureml.ms
  prodProjectEndpoint = https://proj-foundryagent-prod.api.azureml.ms
  acrLoginServer      = acrfoundryagentshared.azurecr.io
```

---

## 3. Configure GitHub repository

### 3a. Create GitHub Environments

In your repository → **Settings → Environments**, create three environments:

| Environment | Required reviewers | Protection rules |
|-------------|-------------------|-----------------|
| `dev` | None | None |
| `test` | 1 reviewer (ML lead or QA) | None |
| `prod` | 2 reviewers (team leads) | Deployment branches: `main` only |

### 3b. Add secrets to each environment

For **each environment** (`dev`, `test`, `prod`), add these secrets:

| Secret | Value |
|--------|-------|
| `AZURE_CLIENT_ID` | App registration client ID (from OIDC setup below) |
| `AZURE_TENANT_ID` | Your Azure AD tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Your Azure subscription ID |
| `FOUNDRY_ENDPOINT_DEV` | `devProjectEndpoint` from `azd up` |
| `FOUNDRY_ENDPOINT_TEST` | `testProjectEndpoint` from `azd up` |
| `FOUNDRY_ENDPOINT_PROD` | `prodProjectEndpoint` from `azd up` |
| `AZURE_CONTAINER_REGISTRY` | `acrLoginServer` from `azd up` |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | From Azure portal → App Insights → Connection string |

### 3c. Configure OIDC Workload Identity Federation

This allows GitHub Actions to authenticate to Azure without stored credentials.

```bash
# Create an app registration
APP_ID=$(az ad app create --display-name "foundry-agents-cicd" --query appId -o tsv)
az ad sp create --id $APP_ID

# Add federated credentials for each environment
for ENV in dev test prod; do
  az ad app federated-credential create \
    --id $APP_ID \
    --parameters "{
      \"name\": \"github-${ENV}\",
      \"issuer\": \"https://token.actions.githubusercontent.com\",
      \"subject\": \"repo:your-org/foundry-agents-lifecycle:environment:${ENV}\",
      \"audiences\": [\"api://AzureADTokenExchange\"]
    }"
done

echo "Client ID: $APP_ID"
```

Grant the service principal Contributor access to each resource group (or use the managed identities provisioned by the Bicep module for narrower scope):

```bash
for ENV in dev test prod shared; do
  az role assignment create \
    --assignee $APP_ID \
    --role Contributor \
    --scope "/subscriptions/$(az account show --query id -o tsv)/resourceGroups/rg-foundryagent-${ENV}"
done
```

---

## 4. Configure Azure DevOps (alternative to GitHub Actions)

### 4a. Create ADO Environments

In your ADO project → **Pipelines → Environments**, create:

- `dev` — no approval gate
- `test` — add approval check, require 1 approver
- `prod` — add approval check, require 2 approvers; restrict to `main` branch

### 4b. Create Variable Groups

In **Pipelines → Library → Variable Groups**:

**Group: `foundry-dev`**
```
FOUNDRY_ENDPOINT_DEV   = https://proj-foundryagent-dev.api.azureml.ms
AZURE_CONTAINER_REGISTRY = acrfoundryagentshared.azurecr.io
```

**Group: `foundry-test`**
```
FOUNDRY_ENDPOINT_TEST = https://proj-foundryagent-test.api.azureml.ms
```

**Group: `foundry-prod`**
```
FOUNDRY_ENDPOINT_PROD = https://proj-foundryagent-prod.api.azureml.ms
APPLICATIONINSIGHTS_CONNECTION_STRING = InstrumentationKey=...
```

### 4c. Create the service connection

**Project Settings → Service connections → New service connection → Azure Resource Manager → Workload Identity Federation (automatic)**

Name the connection: `azure-oidc-connection`

---

## 5. Verify local setup

```bash
# Validate agent config
python scripts/validate_agent_config.py --config agent.yaml

# Run tests
pytest tests/ -v

# Run evaluations with mock runner (no Azure endpoint needed)
python scripts/run_evaluations.py \
    --dataset eval/datasets/golden_set.jsonl \
    --output  eval/results/local-results.json

# Check gates
python scripts/check_eval_gates.py \
    --results eval/results/local-results.json \
    --env ci
```

Expected output:
```
────────────────────────────────────────────────
  Evaluation Summary  [CI]
────────────────────────────────────────────────
  Records evaluated    : 10
  Hallucination rate   : 0.0%
  Task completion      : 100.0%
  Grounded responses   : 90.0%
  Policy violations    : 0
  p95 latency          : 450 ms
────────────────────────────────────────────────

  All evaluation gates passed — proceeding to deployment.
```

---

## 6. First deployment

Push to `main` to trigger the pipeline:

```bash
git add -A
git commit -m "feat: initial agent implementation"
git push origin main
```

Monitor the pipeline run in GitHub Actions or Azure DevOps. Approve the `test` and `prod` environment gates when prompted.

---

## Troubleshooting

**`DefaultAzureCredential` fails locally**
```bash
az login
az account set --subscription <your-subscription-id>
```

**Foundry endpoint 401 / auth error**
Verify the managed identity or service principal has the `Azure AI Developer` role on the Foundry project resource.

**Docker build fails in CI**
Ensure the runner has Docker daemon available (`ubuntu-latest` does by default in GitHub Actions).

**Evaluation gate fails in CI**
The mock runner returns stub results; if gates fail, check `eval/results/results.json` and compare against thresholds in `scripts/check_eval_gates.py`.
