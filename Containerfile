# syntax=docker/dockerfile:1

FROM docker.io/library/python:3.13-slim-trixie AS builder

RUN pip install --no-cache-dir "poetry>=2,<3" \
    && python3 -m venv /opt/venv

ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:${PATH}" \
    POETRY_VIRTUALENVS_CREATE=false \
    POETRY_NO_INTERACTION=1

WORKDIR /app

COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root --no-cache

COPY sdr_mcp ./sdr_mcp
RUN poetry build --format wheel --no-cache \
    && /opt/venv/bin/pip install --no-cache-dir --no-deps dist/*.whl

# Client CLIs live in their own stage: no project sources are copied here, so these layers
# stay cached across code changes. One RUN per client, so updating one keeps the others cached.
# Force a fresh download of a single client: podman build --build-arg CLAUDE_REFRESH=$(date +%s)
FROM docker.io/library/python:3.13-slim-trixie AS clients

RUN rm -f /etc/apt/apt.conf.d/docker-clean
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl

ENV HOME=/opt/sdr-clients
RUN mkdir -p "${HOME}"

ARG CLAUDE_REFRESH=0
RUN : "${CLAUDE_REFRESH}" && curl -fsSL https://claude.ai/install.sh | bash

ARG AGY_REFRESH=0
RUN : "${AGY_REFRESH}" && curl -fsSL https://antigravity.google/cli/install.sh | bash

ARG OPENCODE_REFRESH=0
RUN : "${OPENCODE_REFRESH}" && curl -fsSL https://opencode.ai/v2/install | bash

FROM docker.io/library/python:3.13-slim-trixie AS runtime

LABEL org.opencontainers.image.title="hackrf-sdr-mcp" \
      org.opencontainers.image.description="RX-only stdio MCP server for HackRF One"

RUN apt-get update \
    && apt-get install -y --no-install-recommends hackrf usbutils \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 1000 sdr \
    && useradd --uid 1000 --gid 1000 --create-home --shell /bin/bash sdr \
    && mkdir -p /app /data/sdr_runs \
    && chown -R 1000:1000 /app /data/sdr_runs

COPY --from=builder /opt/venv /opt/venv

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp \
    SDR_RUNS_ROOT=/data/sdr_runs \
    SDR_MAX_DISK_GIB=5.0

WORKDIR /app
USER 1000:1000
VOLUME ["/data/sdr_runs"]

CMD ["python", "-m", "sdr_mcp.server"]

# All-in-one image (default): MCP server plus the claude, agy and opencode CLIs.
# podman-run.sh always passes --target explicitly; this stage is also the default (last) target.
FROM runtime AS full

USER root
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git ripgrep less

# Clients are installed outside the runtime HOME: /home/sdr is a bind mount (sign-in tokens,
# history) and would hide anything installed there.
COPY --from=clients --chown=1000:1000 /opt/sdr-clients /opt/sdr-clients
RUN mkdir -p /home/sdr /workspace && chown 1000:1000 /home/sdr /workspace

COPY container/entrypoint.sh /usr/local/bin/sdr-entrypoint
COPY container/agy_mcp_config.json /opt/sdr-mcp/agy_mcp_config.json
COPY --chown=1000:1000 container/mcp.json /workspace/.mcp.json
COPY --chown=1000:1000 container/opencode.jsonc /workspace/opencode.jsonc

USER 1000:1000
ENV HOME=/home/sdr \
    PATH="/opt/sdr-clients/.local/bin:/opt/sdr-clients/.opencode/bin:/opt/sdr-clients/.antigravity/bin:/opt/sdr-clients/.gemini/antigravity-cli/bin:${PATH}"

WORKDIR /workspace
VOLUME ["/home/sdr"]
ENTRYPOINT ["/usr/local/bin/sdr-entrypoint"]
CMD ["bash"]
