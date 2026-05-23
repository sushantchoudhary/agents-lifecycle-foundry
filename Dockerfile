# Dockerfile — Hosted Agent Container Image
# Multi-stage build: keeps the final image lean.
# The container is pushed to ACR and referenced by the Foundry agent version.

# ── Stage 1: dependency builder ────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# Install build tools (needed for some C-extension packages)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --user --no-cache-dir -r requirements.txt


# ── Stage 2: runtime image ─────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# Security: run as non-root
RUN addgroup --system agent && adduser --system --ingroup agent agent

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /root/.local /home/agent/.local

# Copy application source
COPY src/ ./src/
COPY agent.yaml .

# Ensure user scripts are on PATH
ENV PATH="/home/agent/.local/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Health-check endpoint expected by Foundry Agent Service
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import src.agent.agent; print('ok')" || exit 1

USER agent

# Entry point: the agent framework's built-in serve command
ENTRYPOINT ["python", "-m", "src.agent.agent"]
