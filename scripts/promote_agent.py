#!/usr/bin/env python3
"""
promote_agent.py — Cross-Environment Agent Version Promotion

Promotes an immutable agent version from one Foundry project to another.
This is the core CD promotion step between Dev → Test → Prod.

Rollback: run with --from-env prod --to-env prod and a previous --agent-version.

Usage:
    python scripts/promote_agent.py \\
        --from-env         dev \\
        --to-env           test \\
        --agent-version    agent_abc123 \\
        --foundry-endpoint $FOUNDRY_ENDPOINT_TEST

    # Rollback:
    python scripts/promote_agent.py \\
        --from-env         prod \\
        --to-env           prod \\
        --agent-version    $PREVIOUS_AGENT_VERSION \\
        --foundry-endpoint $FOUNDRY_ENDPOINT_PROD
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

logger = logging.getLogger(__name__)


def get_agent_version(source_endpoint: str, agent_version_id: str) -> dict:
    """
    Retrieve the full agent definition from the source environment.
    Returns a dict with model, instructions, tools, and metadata.
    """
    logger.info("Fetching agent version '%s' from source endpoint", agent_version_id)
    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=source_endpoint, credential=credential)

    agent = client.agents.get_agent(agent_version_id)
    return {
        "name": agent.name,
        "model": agent.model,
        "instructions": agent.instructions,
        "tools": [t.model_dump() if hasattr(t, "model_dump") else dict(t) for t in (agent.tools or [])],
        "metadata": dict(agent.metadata or {}),
    }


def create_promoted_version(
    target_endpoint: str,
    agent_def: dict,
    from_env: str,
    to_env: str,
    agent_version_id: str,
) -> str:
    """
    Create a copy of the agent version in the target Foundry project.
    Preserves all definition fields; updates environment metadata.
    Returns the new agent version ID in the target environment.
    """
    logger.info("Promoting to %s environment at %s", to_env.upper(), target_endpoint)

    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=target_endpoint, credential=credential)

    # Carry forward metadata but stamp the new environment and provenance
    metadata = agent_def.get("metadata", {}).copy()
    metadata["environment"] = to_env
    metadata["promoted_from"] = from_env
    metadata["source_version_id"] = agent_version_id

    promoted = client.agents.create_agent(
        model=agent_def["model"],
        name=agent_def["name"],
        instructions=agent_def["instructions"],
        tools=agent_def["tools"],
        metadata=metadata,
    )
    logger.info("Promoted agent version: %s → %s", agent_version_id, promoted.id)
    return promoted.id


def promote(
    from_env: str,
    to_env: str,
    agent_version_id: str,
    source_endpoint: str,
    target_endpoint: str,
    dry_run: bool = False,
) -> str:
    """Orchestrate the full promotion flow. Returns new version ID in target env."""
    logger.info(
        "Promotion: %s → %s | version: %s",
        from_env.upper(),
        to_env.upper(),
        agent_version_id,
    )

    agent_def = get_agent_version(source_endpoint, agent_version_id)
    logger.info(
        "Source agent: name='%s' model='%s' tools=%d",
        agent_def["name"],
        agent_def["model"],
        len(agent_def["tools"]),
    )

    if dry_run:
        logger.info("[DRY RUN] Would promote '%s' to %s. Exiting.", agent_version_id, to_env)
        return f"dry-run-promoted-{to_env}"

    new_version_id = create_promoted_version(
        target_endpoint=target_endpoint,
        agent_def=agent_def,
        from_env=from_env,
        to_env=to_env,
        agent_version_id=agent_version_id,
    )
    return new_version_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Promote an agent version between Foundry environments.")
    parser.add_argument("--from-env", required=True, choices=["dev", "test", "prod"])
    parser.add_argument("--to-env", required=True, choices=["dev", "test", "prod"])
    parser.add_argument("--agent-version", required=True, help="Source agent version ID")
    parser.add_argument("--foundry-endpoint", required=True, help="Target environment endpoint URL")
    parser.add_argument(
        "--source-endpoint",
        default=None,
        help="Source environment endpoint URL (defaults to FOUNDRY_ENDPOINT_{FROM_ENV})",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output-version-id", default=None,
                        help="Write promoted version ID to this file")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    # Resolve source endpoint
    source_endpoint = args.source_endpoint or os.getenv(
        f"FOUNDRY_ENDPOINT_{args.from_env.upper()}"
    )
    if not source_endpoint:
        logger.error(
            "Source endpoint not provided. Set --source-endpoint or "
            "FOUNDRY_ENDPOINT_%s environment variable.",
            args.from_env.upper(),
        )
        sys.exit(1)

    try:
        new_version_id = promote(
            from_env=args.from_env,
            to_env=args.to_env,
            agent_version_id=args.agent_version,
            source_endpoint=source_endpoint,
            target_endpoint=args.foundry_endpoint,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        logger.exception("Promotion failed: %s", exc)
        sys.exit(1)

    if args.output_version_id:
        from pathlib import Path
        Path(args.output_version_id).write_text(new_version_id)
        logger.info("Promoted version ID written to %s", args.output_version_id)

    print(new_version_id)
    logger.info(
        "Promotion complete: %s → %s | new version: %s",
        args.from_env.upper(),
        args.to_env.upper(),
        new_version_id,
    )


if __name__ == "__main__":
    main()
