# foundry-agents-lifecycle

> **CI/CD for AI Agents on Microsoft Foundry** — a production-ready reference implementation for building, evaluating, deploying, and governing AI agents at enterprise scale.

[![CI](https://github.com/your-org/foundry-agents-lifecycle/actions/workflows/github-actions-pipeline.yml/badge.svg)](https://github.com/your-org/foundry-agents-lifecycle/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## Architecture overview

```
Developer commit
      │
 CI Pipeline
 ├── Docker build (hosted) / YAML validation (prompt)
 ├── Static checks: ruff · bandit · schema validation
 ├── Unit tests + tool tests (pytest)
 └── Evaluation gate ← quality · safety · performance
      │
 Agent Version created  ← immutable, versioned artefact
      │
 CD Pipeline
 ├── Stage 1 → Dev Foundry Project     (smoke tests + eval gate)
 ├── Stage 2 → Test / QA Project       (scenario tests + HITL + approval)
 └── Stage 3 → Production Project      (enable endpoint + monitoring)
      │
 Microsoft Foundry Agent Service
 └── Versioned runtime · Entra identity · RBAC · Observability
      │
 Control Plane
 └── Agent registry · Governance · Continuous evaluation
```

## Repository structure

```
foundry-agents-lifecycle/
├── .github/workflows/
│   └── github-actions-pipeline.yml   # Primary CI/CD pipeline
├── azure-devops/
│   └── azure-devops-pipeline.yml     # Alternative ADO pipeline
├── src/agent/
│   ├── agent.py                      # Agent implementation
│   └── tools.py                      # Tool definitions
├── scripts/
│   ├── validate_agent_config.py      # Schema validation
│   ├── run_evaluations.py            # Evaluation runner
│   ├── check_eval_gates.py           # Gate enforcement
│   ├── deploy_agent.py               # Deploy to Foundry project
│   ├── promote_agent.py              # Cross-environment promotion
│   ├── get_active_version.py         # Version introspection
│   ├── enable_agent_endpoint.py      # Activate production endpoint
│   └── delete_agent_version.py       # Rollback / cleanup
├── eval/
│   ├── datasets/
│   │   ├── golden_set.jsonl          # CI evaluation dataset
│   │   └── scenario_set.jsonl        # QA scenario dataset
│   └── results/                      # Evaluation output (gitignored)
├── infra/
│   ├── main.bicep                    # Top-level IaC entry point
│   └── modules/
│       ├── foundry-project.bicep     # Foundry project per environment
│       └── container-registry.bicep  # ACR for hosted agents
├── tests/
│   ├── unit/test_agent.py            # Agent logic unit tests
│   └── tools/test_tools.py           # Tool integration tests
├── agent.yaml                        # Agent definition
├── Dockerfile                        # Hosted agent container image
├── requirements.txt                  # Python dependencies
└── pyproject.toml                    # Project metadata and tool config
```

## Prerequisites

| Tool | Version | Purpose |
|------|---------|---------|
| Python | ≥ 3.11 | Agent runtime and scripts |
| Azure CLI | ≥ 2.57 | Azure resource management |
| Azure Developer CLI (`azd`) | ≥ 1.9 | Environment provisioning |
| Docker | ≥ 24 | Container build (hosted agents) |

## Quick start

### 1. Clone and install dependencies

```bash
git clone https://github.com/your-org/foundry-agents-lifecycle
cd foundry-agents-lifecycle
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Provision infrastructure

```bash
azd auth login
azd up   # Provisions Foundry projects (dev/test/prod) + ACR
```

### 3. Set required environment variables

```bash
export FOUNDRY_ENDPOINT_DEV="https://<your-dev-project>.api.azureml.ms"
export FOUNDRY_ENDPOINT_TEST="https://<your-test-project>.api.azureml.ms"
export FOUNDRY_ENDPOINT_PROD="https://<your-prod-project>.api.azureml.ms"
export AZURE_CONTAINER_REGISTRY="myregistry.azurecr.io"
```

### 4. Run CI checks locally

```bash
# Static checks
ruff check .
bandit -r src/ -ll
python scripts/validate_agent_config.py --config agent.yaml

# Tests
pytest tests/unit/ -v
pytest tests/tools/ -v

# Evaluation gate
python scripts/run_evaluations.py \
    --dataset eval/datasets/golden_set.jsonl \
    --output  eval/results/results.json

python scripts/check_eval_gates.py \
    --results eval/results/results.json \
    --max-hallucination 0.05 \
    --min-task-completion 0.90 \
    --max-latency-p95 4000
```

### 5. Deploy to Dev

```bash
python scripts/deploy_agent.py \
    --env dev \
    --image myregistry.azurecr.io/myagent:$(git rev-parse --short HEAD) \
    --foundry-endpoint $FOUNDRY_ENDPOINT_DEV \
    --agent-config agent.yaml
```

## Evaluation gate thresholds

| Category | Metric | CI threshold | Prod threshold |
|----------|--------|-------------|----------------|
| Quality | Hallucination rate | < 5% | < 3% |
| Quality | Task completion rate | > 90% | > 95% |
| Safety | Grounded response rate | > 95% | > 98% |
| Safety | Policy violations | 0 | 0 |
| Performance | p95 latency | < 4,000 ms | < 3,000 ms |
| Cost | Token usage per query | Track only | Alert on > 20% regression |

## Environment topology

Three isolated Foundry projects (Option A — recommended for production):

```
Dev Project  →  Test / QA Project  →  Production Project
    ↑                  ↑                      ↑
 Dev SPN only    CI/CD SPN (promote)    Required reviewers
```

## Rollback

```bash
# Activate a previous known-good agent version
python scripts/promote_agent.py \
    --from-env prod --to-env prod \
    --agent-version $PREVIOUS_AGENT_VERSION \
    --foundry-endpoint $FOUNDRY_ENDPOINT_PROD
```

## Pipeline files

- **GitHub Actions**: `.github/workflows/github-actions-pipeline.yml` — uses OIDC Workload Identity Federation (no stored credentials)
- **Azure DevOps**: `azure-devops/azure-devops-pipeline.yml` — uses ADO Environments with required approvers and per-environment variable groups

## References

- [Microsoft Foundry documentation](https://learn.microsoft.com/en-us/azure/ai-foundry/)
- [azure-ai-projects Python SDK](https://pypi.org/project/azure-ai-projects/)
- [azure-ai-evaluation Python SDK](https://pypi.org/project/azure-ai-evaluation/)
- [Azure Developer CLI (azd)](https://learn.microsoft.com/en-us/azure/developer/azure-developer-cli/)
- [Automate deployment of Microsoft Foundry agents](https://learn.microsoft.com/en-us/azure/ai-foundry/agents/ci-cd)

## License

MIT
