#!/usr/bin/env bash
# Seed the agy MCP config into the (persistent) home on first start, then exec the command.
set -euo pipefail

agy_cfg="${HOME}/.gemini/config/mcp_config.json"
if [[ ! -e "${agy_cfg}" ]]; then
    mkdir -p "$(dirname "${agy_cfg}")"
    cp /opt/sdr-mcp/agy_mcp_config.json "${agy_cfg}"
fi

exec "$@"
