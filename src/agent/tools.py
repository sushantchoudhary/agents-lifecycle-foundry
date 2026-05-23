"""
tools.py — Agent Tool Implementations

Each function corresponds to a tool declared in agent.yaml.
Foundry calls these via the function-call protocol during a run.
"""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


def search_knowledge_base(query: str, top_k: int = 5) -> dict[str, Any]:
    """
    Search the internal knowledge base for documents matching the query.

    In production this would call an Azure AI Search index or similar.
    The stub returns a plausible structure for testing.

    Args:
        query:  Full-text search query.
        top_k:  Maximum number of results to return (default 5).

    Returns:
        dict with 'results' list, each item having 'id', 'title', 'snippet', 'score'.
    """
    endpoint = os.getenv("SEARCH_ENDPOINT")
    if not endpoint:
        logger.warning("SEARCH_ENDPOINT not configured — returning stub results")
        return {
            "results": [
                {
                    "id": "doc-001",
                    "title": "Product FAQ",
                    "snippet": f"Stub result for query: '{query}'",
                    "score": 0.95,
                }
            ],
            "total": 1,
        }

    # Production: call Azure AI Search REST API or SDK here
    # from azure.search.documents import SearchClient
    # client = SearchClient(endpoint, index_name, credential)
    # results = client.search(query, top=top_k, select=["id","title","snippet"])
    # return {"results": [dict(r) for r in results], "total": results.get_count()}

    logger.info("search_knowledge_base: query='%s' top_k=%d endpoint=%s", query, top_k, endpoint)
    return {"results": [], "total": 0}


def get_ticket_status(ticket_id: str) -> dict[str, Any]:
    """
    Retrieve the current status of a support ticket.

    Args:
        ticket_id:  Support ticket identifier, e.g. 'TKT-12345'.

    Returns:
        dict with 'ticket_id', 'status', 'summary', 'updated_at'.
    """
    # Validate ticket ID format
    if not ticket_id.startswith("TKT-") or not ticket_id[4:].isdigit():
        return {
            "error": f"Invalid ticket ID format: '{ticket_id}'. Expected TKT-NNNNN.",
            "ticket_id": ticket_id,
        }

    endpoint = os.getenv("TICKETING_ENDPOINT")
    if not endpoint:
        logger.warning("TICKETING_ENDPOINT not configured — returning stub status")
        return {
            "ticket_id": ticket_id,
            "status": "open",
            "summary": f"Stub status for ticket {ticket_id}",
            "updated_at": "2024-01-01T00:00:00Z",
        }

    # Production: call ticketing system API here
    logger.info("get_ticket_status: ticket_id='%s' endpoint=%s", ticket_id, endpoint)
    return {
        "ticket_id": ticket_id,
        "status": "unknown",
        "summary": "Could not retrieve ticket status",
        "updated_at": None,
    }
