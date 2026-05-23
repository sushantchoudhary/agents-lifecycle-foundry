#!/usr/bin/env python3
"""
delete_agent_version.py — Delete a specific agent version from a Foundry project.

Used for:
  - Rollback: delete the failing version after rolling back to a known-good one
  - Cleanup: remove old dev/test agent versions

Usage:
    python scripts/delete_agent_version.py \\
        --agent-version    $AGENT_VERSION \\
        --foundry-endpoint $FOUNDRY_ENDPOINT_PROD

    # Dry run (show what would be deleted):
    python scripts/delete_agent_version.py \\
        --agent-version    $AGENT_VERSION \\
        --foundry-endpoint $FOUNDRY_ENDPOINT_PROD \\
        --dry-run
"""

from __future__ import annotations

import argparse
import logging
import sys

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

logger = logging.getLogger(__name__)


def delete_version(endpoint: str, agent_version_id: str, dry_run: bool = False) -> None:
    """Delete the specified agent version from the Foundry project."""
    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=endpoint, credential=credential)

    # Verify the version exists before attempting deletion
    try:
        agent = client.agents.get_agent(agent_version_id)
        logger.info(
            "Found agent version: id=%s name='%s' model=%s",
            agent.id,
            agent.name,
            agent.model,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Agent version '%s' not found: %s", agent_version_id, exc)
        sys.exit(1)

    if dry_run:
        logger.info("[DRY RUN] Would delete agent version: %s", agent_version_id)
        return

    client.agents.delete_agent(agent_version_id)
    logger.info("Deleted agent version: %s", agent_version_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete an agent version from a Foundry project.")
    parser.add_argument("--agent-version", required=True, help="Agent version ID to delete")
    parser.add_argument("--foundry-endpoint", required=True, help="Foundry project endpoint URL")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be deleted without deleting")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Skip confirmation prompt (required for non-interactive CI runs)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    if not args.dry_run and not args.confirm:
        confirm = input(
            f"Delete agent version '{args.agent_version}'? "
            "This action cannot be undone. Type 'yes' to confirm: "
        )
        if confirm.strip().lower() != "yes":
            logger.info("Deletion cancelled.")
            sys.exit(0)

    try:
        delete_version(
            endpoint=args.foundry_endpoint,
            agent_version_id=args.agent_version,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        logger.exception("Deletion failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
