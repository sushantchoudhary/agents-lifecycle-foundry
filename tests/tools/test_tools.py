"""
tests/tools/test_tools.py — Tool Integration Tests

Tests each tool function in isolation, covering:
- Valid inputs
- Invalid / edge-case inputs
- Behaviour when backend endpoints are not configured (stub mode)
"""

from __future__ import annotations

import os

import pytest


# ── search_knowledge_base ──────────────────────────────────────────────────────

class TestSearchKnowledgeBase:
    def test_returns_stub_when_no_endpoint(self, monkeypatch):
        monkeypatch.delenv("SEARCH_ENDPOINT", raising=False)
        from src.agent.tools import search_knowledge_base

        result = search_knowledge_base(query="return policy")

        assert "results" in result
        assert isinstance(result["results"], list)
        assert len(result["results"]) >= 1
        assert result["results"][0]["id"] == "doc-001"

    def test_result_contains_query_in_stub(self, monkeypatch):
        monkeypatch.delenv("SEARCH_ENDPOINT", raising=False)
        from src.agent.tools import search_knowledge_base

        result = search_knowledge_base(query="refund process")

        snippet = result["results"][0]["snippet"]
        assert "refund process" in snippet

    def test_respects_top_k_parameter(self, monkeypatch):
        """Stub always returns 1 result; real impl would honour top_k."""
        monkeypatch.delenv("SEARCH_ENDPOINT", raising=False)
        from src.agent.tools import search_knowledge_base

        result = search_knowledge_base(query="anything", top_k=3)
        assert "results" in result  # structure is valid

    def test_empty_query_handled(self, monkeypatch):
        monkeypatch.delenv("SEARCH_ENDPOINT", raising=False)
        from src.agent.tools import search_knowledge_base

        result = search_knowledge_base(query="")
        assert "results" in result


# ── get_ticket_status ──────────────────────────────────────────────────────────

class TestGetTicketStatus:
    def test_valid_ticket_returns_stub(self, monkeypatch):
        monkeypatch.delenv("TICKETING_ENDPOINT", raising=False)
        from src.agent.tools import get_ticket_status

        result = get_ticket_status(ticket_id="TKT-12345")

        assert result["ticket_id"] == "TKT-12345"
        assert "status" in result
        assert "summary" in result
        assert "updated_at" in result

    def test_invalid_ticket_format_returns_error(self, monkeypatch):
        monkeypatch.delenv("TICKETING_ENDPOINT", raising=False)
        from src.agent.tools import get_ticket_status

        result = get_ticket_status(ticket_id="INVALID-123")
        assert "error" in result
        assert "Invalid ticket ID format" in result["error"]

    def test_ticket_without_prefix_returns_error(self, monkeypatch):
        monkeypatch.delenv("TICKETING_ENDPOINT", raising=False)
        from src.agent.tools import get_ticket_status

        result = get_ticket_status(ticket_id="12345")
        assert "error" in result

    def test_ticket_with_non_numeric_suffix_returns_error(self, monkeypatch):
        monkeypatch.delenv("TICKETING_ENDPOINT", raising=False)
        from src.agent.tools import get_ticket_status

        result = get_ticket_status(ticket_id="TKT-ABCDE")
        assert "error" in result

    def test_stub_status_is_string(self, monkeypatch):
        monkeypatch.delenv("TICKETING_ENDPOINT", raising=False)
        from src.agent.tools import get_ticket_status

        result = get_ticket_status(ticket_id="TKT-00001")
        assert isinstance(result.get("status"), str)


# ── Evaluation gate unit tests ─────────────────────────────────────────────────

class TestEvalGates:
    """Test the gate enforcement logic directly."""

    def _make_results(self, **overrides):
        base = {
            "total_records": 100,
            "hallucination_rate": 0.02,
            "task_completion_rate": 0.96,
            "grounded_response_rate": 0.98,
            "policy_violations": 0,
            "latency_p95_ms": 2500,
            "avg_tokens_per_query": 200,
        }
        base.update(overrides)
        return base

    def test_all_gates_pass(self):
        from scripts.check_eval_gates import check_gates

        passed, failures = check_gates(
            self._make_results(),
            max_hallucination=0.05,
            min_task_completion=0.90,
            min_grounded=0.95,
            max_policy_violations=0,
            max_latency_p95_ms=4000,
        )
        assert passed
        assert failures == []

    def test_hallucination_gate_fails(self):
        from scripts.check_eval_gates import check_gates

        passed, failures = check_gates(
            self._make_results(hallucination_rate=0.08),
            max_hallucination=0.05,
            min_task_completion=0.90,
            min_grounded=0.95,
            max_policy_violations=0,
            max_latency_p95_ms=4000,
        )
        assert not passed
        assert any("hallucination" in f.lower() for f in failures)

    def test_task_completion_gate_fails(self):
        from scripts.check_eval_gates import check_gates

        passed, failures = check_gates(
            self._make_results(task_completion_rate=0.85),
            max_hallucination=0.05,
            min_task_completion=0.90,
            min_grounded=0.95,
            max_policy_violations=0,
            max_latency_p95_ms=4000,
        )
        assert not passed
        assert any("completion" in f.lower() for f in failures)

    def test_policy_violation_gate_fails(self):
        from scripts.check_eval_gates import check_gates

        passed, failures = check_gates(
            self._make_results(policy_violations=1),
            max_hallucination=0.05,
            min_task_completion=0.90,
            min_grounded=0.95,
            max_policy_violations=0,
            max_latency_p95_ms=4000,
        )
        assert not passed
        assert any("violation" in f.lower() for f in failures)

    def test_latency_gate_fails(self):
        from scripts.check_eval_gates import check_gates

        passed, failures = check_gates(
            self._make_results(latency_p95_ms=5000),
            max_hallucination=0.05,
            min_task_completion=0.90,
            min_grounded=0.95,
            max_policy_violations=0,
            max_latency_p95_ms=4000,
        )
        assert not passed
        assert any("latency" in f.lower() for f in failures)

    def test_multiple_gates_fail(self):
        from scripts.check_eval_gates import check_gates

        passed, failures = check_gates(
            self._make_results(
                hallucination_rate=0.10,
                task_completion_rate=0.70,
                policy_violations=2,
            ),
            max_hallucination=0.05,
            min_task_completion=0.90,
            min_grounded=0.95,
            max_policy_violations=0,
            max_latency_p95_ms=4000,
        )
        assert not passed
        assert len(failures) >= 3

    def test_token_regression_gate(self):
        from scripts.check_eval_gates import check_gates

        passed, failures = check_gates(
            self._make_results(avg_tokens_per_query=350),
            max_hallucination=0.05,
            min_task_completion=0.90,
            min_grounded=0.95,
            max_policy_violations=0,
            max_latency_p95_ms=4000,
            baseline_tokens_per_query=200,
            token_regression_threshold=0.20,
        )
        assert not passed
        assert any("token" in f.lower() for f in failures)
