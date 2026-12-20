# Development image (CPU only).
# Python 3.13 (matches python = "^3.12" in pyproject.toml); includes the non-root user 'vscode' (uid 1000).
FROM mcr.microsoft.com/devcontainers/python:3.13-trixie

# Prefer IPv4 over IPv6 for all name resolution (git, curl, apt, pip, npm, ...).
# Avoids slow/failed connections on networks with broken IPv6 (e.g. --network=host
# sharing the host's stack). Keeps IPv6 usable, just deprioritized.
RUN echo "precedence ::ffff:0:0/96  100" >> /etc/gai.conf

RUN apt-get update \
    # bubblewrap + socat: Claude Code Bash sandbox
    # hackrf + usbutils: HackRF One CLI tools (hackrf_info, hackrf_sweep, hackrf_transfer) and lsusb
    # shellcheck: static analysis / linter for shell scripts
    && apt-get install -y --no-install-recommends bubblewrap socat \
        hackrf usbutils shellcheck \
    && rm -rf /var/lib/apt/lists/*

# Poetry >= 2. Installed into the system Python,
# before VIRTUAL_ENV is set below, so that 'poetry install' can never uninstall poetry itself.
RUN pip install --no-cache-dir "poetry>=2,<3"

# Fixed virtualenv outside the workspace: the workspace is a bind mount and its ./.venv
# belongs to the host (native development without a container). A pre-created venv also
# avoids Poetry's hashed cache path, so PATH can be set statically here.
RUN python3 -m venv /opt/venv \
    && chown -R 1000:1000 /opt/venv

# Set as ENV (not remoteEnv) so every process sees it: terminals, tasks, lifecycle scripts
# and the Python extension. With VIRTUAL_ENV set and virtualenvs.create disabled, Poetry
# installs into /opt/venv instead of creating one of its own.
ENV VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    POETRY_VIRTUALENVS_CREATE=false

RUN mkdir -p /home/vscode/.cache \
    && chown -R 1000:1000 /home/vscode/.cache

USER vscode
