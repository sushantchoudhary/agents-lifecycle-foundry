"""
tests/unit/test_agent.py — Unit tests for agent logic

Tests agent runner initialisation, tool dispatch, and telemetry wiring
without requiring a live Foundry endpoint.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Skip entire module if Azure SDK is not installed (e.g. lightweight CI sandbox)
azure_projects = pytest.importorskip(
    "azure.ai.projects",
    reason="azure-ai-projects not installed — skipping agent unit tests",
)


# ── Fixtures ───────────────────────────────────────────────────────────────────

@pytest.fixture
def mock_foundry_client():
    """Return a mock AIProjectClient."""
    client = MagicMock()

    # Mock agent list (empty by default)
    client.agents.list.return_value = []

    # Mock create_agent
    mock_agent = MagicMock()
    mock_agent.id = "asst_test123"
    mock_agent.name = "my-enterprise-agent"
    mock_agent.model = "gpt-4o"
    mock_agent.tools = []
    mock_agent.metadata = {"environment": "dev", "git_sha": "abc1234"}
    client.agents.create_agent.return_value = mock_agent

    # Mock thread
    mock_thread = MagicMock()
    mock_thread.id = "thread_test456"
    client.agents.create_thread.return_value = mock_thread

    # Mock run (completed)
    mock_run = MagicMock()
    mock_run.id = "run_test789"
    mock_run.status = "completed"
    mock_run.usage = MagicMock(prompt_tokens=120, completion_tokens=80)
    client.agents.create_and_process_run.return_value = mock_run

    # Mock messages
    mock_msg = MagicMock()
    mock_msg.role = "assistant"
    mock_content = MagicMock()
    mock_content.text.value = "This is a grounded test response."
    mock_msg.content = [mock_content]
    mock_messages = MagicMock()
    mock_messages.data = [mock_msg]
    client.agents.list_messages.return_value = mock_messages

    return client


@pytest.fixture
def agent_runner(mock_foundry_client):
    """Return an AgentRunner with a mocked client."""
    with (
        patch("src.agent.agent.DefaultAzureCredential"),
        patch("src.agent.agent.AIProjectClient", return_value=mock_foundry_client),
        patch("src.agent.agent.configure_telemetry", return_value=MagicMock()),
    ):
        from src.agent.agent import AgentRunner
        runner = AgentRunner(endpoint="https://mock.foundry.endpoint")
        runner.client = mock_foundry_client
        runner._agent_id = "asst_test123"
        return runner


# ── ensure_agent tests ─────────────────────────────────────────────────────────

class TestEnsureAgent:
    def test_creates_agent_when_none_exist(self, agent_runner, mock_foundry_client):
        agent_runner._agent_id = None
        mock_foundry_client.agents.list.return_value = []

        version_id = agent_runner.ensure_agent()

        mock_foundry_client.agents.create_agent.assert_called_once()
        assert version_id == "asst_test123"

    def test_reuses_existing_agent(self, agent_runner, mock_foundry_client):
        existing = MagicMock()
        existing.id = "asst_existing99"
        existing.name = "my-enterprise-agent"
        mock_foundry_client.agents.list.return_value = [existing]

        agent_runner._agent_id = None
        version_id = agent_runner.ensure_agent()

        mock_foundry_client.agents.create_agent.assert_not_called()
        assert version_id == "asst_existing99"


# ── process() tests ────────────────────────────────────────────────────────────

class TestProcess:
    def test_returns_response_on_success(self, agent_runner, mock_foundry_client):
        result = agent_runner.process("Tell me about our return policy.")

        assert result["response"] == "This is a grounded test response."
        assert result["latency_ms"] >= 0
        assert result["input_tokens"] == 120
        assert result["output_tokens"] == 80
        assert isinstance(result["tool_calls"], list)

    def test_creates_thread_and_posts_message(self, agent_runner, mock_foundry_client):
        agent_runner.process("Hello")

        mock_foundry_client.agents.create_thread.assert_called_once()
        mock_foundry_client.agents.create_message.assert_called_once()

    def test_handles_failed_run(self, agent_runner, mock_foundry_client):
        failed_run = MagicMock()
        failed_run.id = "run_failed"
        failed_run.status = "failed"
        failed_run.usage = None
        mock_foundry_client.agents.create_and_process_run.return_value = failed_run

        result = agent_runner.process("Test message")

        assert "failed" in result["response"].lower()
        assert result["latency_ms"] >= 0

    def test_dispatches_tool_call(self, agent_runner, mock_foundry_client):
        """Verify tool calls are dispatched and outputs submitted."""
        # First run requires action, second run completes
        requires_action_run = MagicMock()
        requires_action_run.id = "run_tool"
        requires_action_run.status = "requires_action"

        tool_call = MagicMock()
        tool_call.id = "call_123"
        tool_call.function.name = "search_knowledge_base"
        tool_call.function.arguments = json.dumps({"query": "return policy"})

        requires_action_run.required_action.submit_tool_outputs.tool_calls = [tool_call]

        completed_run = MagicMock()
        completed_run.id = "run_tool"
        completed_run.status = "completed"
        completed_run.usage = MagicMock(prompt_tokens=150, completion_tokens=90)

        mock_foundry_client.agents.create_and_process_run.return_value = requires_action_run
        mock_foundry_client.agents.submit_tool_outputs_and_poll.return_value = completed_run

        result = agent_runner.process("What is the return policy?")

        mock_foundry_client.agents.submit_tool_outputs_and_poll.assert_called_once()
        assert any(tc["name"] == "search_knowledge_base" for tc in result["tool_calls"])


# ── agent.yaml validation integration ─────────────────────────────────────────

class TestAgentConfig:
    def test_agent_yaml_exists(self):
        assert Path("agent.yaml").exists(), "agent.yaml must exist at project root"

    def test_agent_yaml_is_valid_yaml(self):
        import yaml
        with open("agent.yaml") as fh:
            config = yaml.safe_load(fh)
        assert config is not None

    def test_agent_yaml_has_required_fields(self):
        import yaml
        with open("agent.yaml") as fh:
            config = yaml.safe_load(fh)
        assert config["apiVersion"].startswith("foundry/")
        assert config["kind"] == "Agent"
        assert "name" in config["metadata"]
        assert "model" in config["spec"]
        assert "instructions" in config["spec"]
