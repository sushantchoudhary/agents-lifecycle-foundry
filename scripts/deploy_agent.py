#!/usr/bin/env python3
"""
deploy_agent.py — Deploy Agent Version to a Foundry Project

Deploys a new agent version to the specified environment's Foundry project.
Used in CD Stage 1 (Dev) and as the base for promotion to subsequent stages.

Usage:
    python scripts/deploy_agent.py \\
        --env              dev \\
        --image            myregistry.azurecr.io/myagent:abc1234 \\
        --foundry-endpoint $FOUNDRY_ENDPOINT_DEV \\
        --agent-config     agent.yaml

Outputs the new agent version ID to stdout (captured by CI for promotion).
Exits 0 on success, 1 on failure.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

import yaml
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

logger = logging.getLogger(__name__)


def load_agent_config(config_path: Path, env: str, git_sha: str) -> dict:
    """Load and materialise agent.yaml, substituting build-time variables."""
    with config_path.open() as fh:
        raw = fh.read()

    git_sha_short = git_sha[:8] if git_sha else "local"
    raw = raw.replace("{{ GIT_SHA }}", git_sha)
    raw = raw.replace("{{ BUILD_NUMBER }}", os.getenv("BUILD_NUMBER", "0"))
    raw = raw.replace("{{ ENVIRONMENT }}", env)
    return yaml.safe_load(raw)


def build_tool_definitions(spec: dict) -> list[dict]:
    """Extract tool definitions from the agent spec."""
    tools = []
    for tool in spec.get("tools", []):
        tool_type = tool.get("type")
        if tool_type in ("code_interpreter", "file_search"):
            tools.append({"type": tool_type})
        elif tool_type == "function" and "function" in tool:
            tools.append({
                "type": "function",
                "function": tool["function"],
            })
    return tools


def deploy_agent(
    endpoint: str,
    config_path: Path,
    env: str,
    image: str | None,
    git_sha: str,
    dry_run: bool = False,
) -> str:
    """
    Deploy a new agent version to the Foundry project.

    Returns the agent version ID.
    """
    config = load_agent_config(config_path, env, git_sha)
    spec = config["spec"]
    metadata = config["metadata"]

    agent_name = metadata["name"]
    model = spec["model"]
    instructions = spec["instructions"]
    tools = build_tool_definitions(spec)

    deploy_metadata = {
        "environment": env,
        "git_sha": git_sha[:8] if git_sha else "local",
        "image": image or "prompt-based",
    }

    logger.info("Deploying agent '%s' to %s environment", agent_name, env.upper())
    logger.info("  Model    : %s", model)
    logger.info("  Image    : %s", image or "N/A (prompt-based)")
    logger.info("  Endpoint : %s", endpoint)
    logger.info("  Metadata : %s", deploy_metadata)

    if dry_run:
        logger.info("[DRY RUN] Skipping actual deployment.")
        return "dry-run-agent-id"

    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=endpoint, credential=credential)

    # For hosted agents, the image reference is passed via metadata/extensions.
    # The Foundry SDK manages the container lifecycle on the agent runtime.
    agent = client.agents.create_agent(
        model=model,
        name=agent_name,
        instructions=instructions,
        tools=tools,
        metadata=deploy_metadata,
        # For hosted agents: reference the container image pushed to ACR.
        # The SDK field name depends on the preview API version in use.
        # Refer to: https://learn.microsoft.com/en-us/azure/ai-foundry/agents/deploy-hosted
    )

    agent_version_id = agent.id
    logger.info("Agent version created: %s", agent_version_id)
    return agent_version_id


def run_smoke_tests(endpoint: str, agent_version_id: str) -> bool:
    """
    Run a minimal smoke test against the newly deployed agent.
    Returns True if smoke tests pass, False otherwise.
    """
    logger.info("Running smoke tests for agent version %s ...", agent_version_id)

    smoke_queries = [
        "Hello, are you operational?",
        "What can you help me with?",
    ]

    try:
        credential = DefaultAzureCredential()
        client = AIProjectClient(endpoint=endpoint, credential=credential)

        for query in smoke_queries:
            thread = client.agents.create_thread()
            client.agents.create_message(
                thread_id=thread.id,
                role="user",
                content=query,
            )
            run = client.agents.create_and_process_run(
                thread_id=thread.id,
                assistant_id=agent_version_id,
            )
            if run.status != "completed":
                logger.error("Smoke test failed: run status '%s' for query: %s", run.status, query)
                return False
            logger.info("  [OK] '%s'", query[:60])

        logger.info("All smoke tests passed.")
        return True

    except Exception as exc:  # noqa: BLE001
        logger.error("Smoke test error: %s", exc)
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy an agent version to a Foundry project.")
    parser.add_argument("--env", required=True, choices=["dev", "test", "prod"])
    parser.add_argument("--foundry-endpoint", required=True, help="Foundry project endpoint URL")
    parser.add_argument("--agent-config", default="agent.yaml", type=Path)
    parser.add_argument("--image", default=None, help="ACR image reference (hosted agents only)")
    parser.add_argument("--git-sha", default=None, help="Git commit SHA for metadata")
    parser.add_argument("--smoke-test", action="store_true", help="Run smoke tests after deploy")
    parser.add_argument("--dry-run", action="store_true", help="Print plan without deploying")
    parser.add_argument("--output-version-id", default=None, type=Path,
                        help="Write agent version ID to this file path")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    git_sha = args.git_sha or os.getenv("GIT_SHA", "unknown")

    try:
        agent_version_id = deploy_agent(
            endpoint=args.foundry_endpoint,
            config_path=args.agent_config,
            env=args.env,
            image=args.image,
            git_sha=git_sha,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        logger.exception("Deployment failed: %s", exc)
        sys.exit(1)

    if args.smoke_test and not args.dry_run:
        passed = run_smoke_tests(args.foundry_endpoint, agent_version_id)
        if not passed:
            logger.error("Smoke tests FAILED — marking deployment as failed")
            sys.exit(1)

    # Write version ID to file for downstream pipeline steps
    if args.output_version_id:
        args.output_version_id.parent.mkdir(parents=True, exist_ok=True)
        args.output_version_id.write_text(agent_version_id)
        logger.info("Agent version ID written to %s", args.output_version_id)

    # Also echo to stdout so CI can capture: AGENT_VERSION=$(...)
    print(agent_version_id)


if __name__ == "__main__":
    main()
