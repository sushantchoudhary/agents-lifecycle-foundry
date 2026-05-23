"""
agent.py — Enterprise AI Agent
Reference implementation for Microsoft Foundry CI/CD architecture.

This module:
- Defines the AgentRunner that wraps the azure-ai-projects client
- Wires up OpenTelemetry distributed tracing
- Provides a process() entry point for the hosted runtime
- Exposes a __main__ entry point for the container image
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from typing import Any

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource, SERVICE_NAME
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

from src.agent.tools import search_knowledge_base, get_ticket_status

logger = logging.getLogger(__name__)

# ── Observability setup ────────────────────────────────────────────────────────

def configure_telemetry(service_name: str = "foundry-agent") -> trace.Tracer:
    """Configure OpenTelemetry with OTLP exporter → Azure Monitor."""
    resource = Resource(attributes={SERVICE_NAME: service_name})
    provider = TracerProvider(resource=resource)

    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if otlp_endpoint:
        exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        logger.info("OpenTelemetry configured: %s", otlp_endpoint)
    else:
        logger.warning("OTEL_EXPORTER_OTLP_ENDPOINT not set — tracing disabled")

    trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)


# ── Tool registry ──────────────────────────────────────────────────────────────

TOOL_REGISTRY: dict[str, Any] = {
    "search_knowledge_base": search_knowledge_base,
    "get_ticket_status": get_ticket_status,
}


# ── Agent runner ───────────────────────────────────────────────────────────────

class AgentRunner:
    """
    Wraps the Foundry Agent Service client.

    Responsibilities:
    - Create or locate an existing agent version in the Foundry project
    - Open a thread, post a user message, poll for completion
    - Dispatch tool calls to the local tool registry
    - Emit structured telemetry for every request
    """

    def __init__(
        self,
        endpoint: str | None = None,
        agent_name: str = "my-enterprise-agent",
        model: str = "gpt-4o",
        instructions: str = "You are a helpful enterprise assistant.",
    ) -> None:
        self.endpoint = endpoint or os.environ["FOUNDRY_ENDPOINT"]
        self.agent_name = agent_name
        self.model = model
        self.instructions = instructions

        self.credential = DefaultAzureCredential()
        self.client = AIProjectClient(
            endpoint=self.endpoint,
            credential=self.credential,
        )
        self.tracer = configure_telemetry()
        self._agent_id: str | None = None

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def ensure_agent(self, tools: list[dict] | None = None) -> str:
        """
        Idempotent: return an existing agent ID or create a new version.
        In production CI/CD the deploy script handles this; this method
        is for local development convenience.
        """
        for agent in self.client.agents.list():
            if agent.name == self.agent_name:
                logger.info("Found existing agent: %s (%s)", agent.name, agent.id)
                self._agent_id = agent.id
                return agent.id

        tool_definitions = tools or [
            {"type": "code_interpreter"},
            {"type": "file_search"},
        ]
        agent = self.client.agents.create_agent(
            model=self.model,
            name=self.agent_name,
            instructions=self.instructions,
            tools=tool_definitions,
            metadata={
                "version": os.getenv("GIT_SHA", "local"),
                "environment": os.getenv("ENVIRONMENT", "dev"),
            },
        )
        logger.info("Created agent version: %s", agent.id)
        self._agent_id = agent.id
        return agent.id

    # ── Request processing ─────────────────────────────────────────────────────

    def process(self, user_message: str, session_id: str | None = None) -> dict[str, Any]:
        """
        Send a user message to the agent and return the response.

        Returns a dict with:
          - response (str): the agent's reply
          - latency_ms (int): wall-clock time for the request
          - input_tokens (int): prompt token count
          - output_tokens (int): completion token count
          - tool_calls (list): tools invoked during the run
        """
        if not self._agent_id:
            self.ensure_agent()

        with self.tracer.start_as_current_span("agent.process") as span:
            span.set_attribute("session.id", session_id or "")
            span.set_attribute("agent.id", self._agent_id or "")
            span.set_attribute("user.message_length", len(user_message))

            start = time.monotonic()
            tool_calls_made: list[dict] = []

            try:
                # Create a thread and post the user message
                thread = self.client.agents.create_thread()
                self.client.agents.create_message(
                    thread_id=thread.id,
                    role="user",
                    content=user_message,
                )

                # Start a run and poll until terminal state
                run = self.client.agents.create_and_process_run(
                    thread_id=thread.id,
                    assistant_id=self._agent_id,
                )

                # Handle required tool actions (function calls)
                while run.status == "requires_action":
                    tool_calls_made, run = self._dispatch_tools(thread.id, run)

                latency_ms = int((time.monotonic() - start) * 1000)
                span.set_attribute("run.status", run.status)
                span.set_attribute("latency_ms", latency_ms)

                if run.status != "completed":
                    logger.error("Run ended with status: %s", run.status)
                    return {
                        "response": f"Run failed with status: {run.status}",
                        "latency_ms": latency_ms,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "tool_calls": tool_calls_made,
                    }

                # Extract the assistant reply
                messages = self.client.agents.list_messages(thread_id=thread.id)
                assistant_message = next(
                    (m for m in messages.data if m.role == "assistant"), None
                )
                response_text = (
                    assistant_message.content[0].text.value
                    if assistant_message and assistant_message.content
                    else ""
                )

                usage = getattr(run, "usage", None)
                return {
                    "response": response_text,
                    "latency_ms": latency_ms,
                    "input_tokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
                    "output_tokens": getattr(usage, "completion_tokens", 0) if usage else 0,
                    "tool_calls": tool_calls_made,
                }

            except Exception as exc:
                span.record_exception(exc)
                logger.exception("Agent run failed")
                raise

    def _dispatch_tools(self, thread_id: str, run: Any) -> tuple[list[dict], Any]:
        """Resolve required tool calls and submit outputs back to the run."""
        tool_outputs = []
        tool_calls_made = []

        for tool_call in run.required_action.submit_tool_outputs.tool_calls:
            fn_name = tool_call.function.name
            fn_args = json.loads(tool_call.function.arguments)

            logger.info("Dispatching tool: %s(%s)", fn_name, fn_args)
            tool_calls_made.append({"name": fn_name, "args": fn_args})

            fn = TOOL_REGISTRY.get(fn_name)
            if fn:
                try:
                    result = fn(**fn_args)
                    output = json.dumps(result)
                except Exception as exc:  # noqa: BLE001
                    output = json.dumps({"error": str(exc)})
            else:
                output = json.dumps({"error": f"Unknown tool: {fn_name}"})

            tool_outputs.append({"tool_call_id": tool_call.id, "output": output})

        run = self.client.agents.submit_tool_outputs_and_poll(
            thread_id=thread_id,
            run_id=run.id,
            tool_outputs=tool_outputs,
        )
        return tool_calls_made, run


# ── Container entry point ──────────────────────────────────────────────────────

def main() -> None:
    """
    Entry point for the hosted agent container.
    In a real deployment Foundry manages the HTTP layer; this stub
    demonstrates the initialisation pattern.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    endpoint = os.getenv("FOUNDRY_ENDPOINT")
    if not endpoint:
        logger.error("FOUNDRY_ENDPOINT environment variable is required")
        sys.exit(1)

    runner = AgentRunner(endpoint=endpoint)
    runner.ensure_agent()
    logger.info("Agent '%s' ready on endpoint: %s", runner.agent_name, endpoint)

    # Foundry manages the HTTP server; for local testing accept stdin
    if sys.stdin.isatty():
        print("Agent ready. Enter a message (Ctrl+D to exit):")
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            result = runner.process(line)
            print(f"\n[Agent] {result['response']}")
            print(f"[{result['latency_ms']}ms | in={result['input_tokens']} out={result['output_tokens']}]\n")


if __name__ == "__main__":
    main()
