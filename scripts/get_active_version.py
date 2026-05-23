#!/usr/bin/env python3
"""
get_active_version.py — Retrieve the active agent version in a Foundry project.

Usage:
    AGENT_VERSION=$(python scripts/get_active_version.py --env dev)
    AGENT_VERSION=$(python scripts/get_active_version.py \\
        --foundry-endpoint $FOUNDRY_ENDPOINT_DEV \\
        --agent-name my-enterprise-agent)
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

logger = logging.getLogger(__name__)


def get_active_version(endpoint: str, agent_name: str) -> str | None:
    """Return the ID of the most recently created agent with the given name."""
    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=endpoint, credential=credential)

    matching = [a for a in client.agents.list() if a.name == agent_name]
    if not matching:
        return None

    # Most recently created = last in list (or sort by created_at if available)
    return matching[-1].id


def main() -> None:
    parser = argparse.ArgumentParser(description="Get active agent version ID.")
    parser.add_argument("--env", default=None, choices=["dev", "test", "prod"])
    parser.add_argument("--foundry-endpoint", default=None)
    parser.add_argument("--agent-name", default="my-enterprise-agent")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    endpoint = args.foundry_endpoint or (
        os.getenv(f"FOUNDRY_ENDPOINT_{args.env.upper()}") if args.env else None
    ) or os.getenv("FOUNDRY_ENDPOINT")

    if not endpoint:
        logger.error("Provide --foundry-endpoint or FOUNDRY_ENDPOINT environment variable.")
        sys.exit(1)

    version_id = get_active_version(endpoint, args.agent_name)
    if not version_id:
        logger.error("No agent named '%s' found at %s", args.agent_name, endpoint)
        sys.exit(1)

    print(version_id)


if __name__ == "__main__":
    main()
