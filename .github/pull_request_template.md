## Summary

<!-- What does this PR change and why? -->

## Changes

- [ ] Agent definition (`agent.yaml`, `src/agent/`)
- [ ] Evaluation dataset or thresholds
- [ ] CI/CD pipeline
- [ ] Infrastructure (Bicep)
- [ ] Scripts
- [ ] Tests
- [ ] Documentation

## Evaluation impact

<!-- If you changed the agent, instructions, tools, or evaluation datasets:
     - Did you run evaluations locally?
     - Did hallucination / task completion / grounded response rates change?
     - Are the gate thresholds in check_eval_gates.py still appropriate? -->

| Metric | Before | After | Gate threshold |
|--------|--------|-------|---------------|
| Hallucination rate | | | < 5% (CI), < 3% (prod) |
| Task completion | | | > 90% (CI), > 95% (prod) |
| Grounded response | | | > 95% (CI), > 98% (prod) |
| p95 latency | | | < 4,000ms (CI), < 3,000ms (prod) |

## Testing

- [ ] Unit tests pass (`pytest tests/unit/`)
- [ ] Tool tests pass (`pytest tests/tools/`)
- [ ] Agent config validates (`python scripts/validate_agent_config.py --config agent.yaml`)
- [ ] Evaluation gates pass (`python scripts/run_evaluations.py ...` + `check_eval_gates.py`)

## Deployment notes

<!-- Any rollback concerns? Dependencies on infrastructure changes?
     Breaking changes to the agent API or tool contracts? -->

## Reviewer checklist

- [ ] Evaluation dataset changes are intentional and reviewed
- [ ] Gate thresholds have not been weakened without justification
- [ ] No secrets, credentials, or PII in the diff
- [ ] IaC changes have been reviewed by cloud engineering
