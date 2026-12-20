"""AI CLI client registry, config formats and checks."""

from sdr_mcp.clients.checks import build_server_entry, check_client_config, provision, verify_client_cli
from sdr_mcp.clients.formats import (
    ConfigError,
    McpServersFormat,
    OpencodeEntry,
    OpencodeFormat,
    StdioEntry,
)
from sdr_mcp.clients.registry import (
    AGY,
    ALIASES,
    CLAUDE,
    CLIENTS,
    OPENCODE,
    ClientSelection,
    ClientSpec,
    resolve_clients,
)

__all__ = [
    "AGY",
    "ALIASES",
    "CLAUDE",
    "CLIENTS",
    "OPENCODE",
    "ClientSelection",
    "ClientSpec",
    "ConfigError",
    "McpServersFormat",
    "OpencodeEntry",
    "OpencodeFormat",
    "StdioEntry",
    "build_server_entry",
    "check_client_config",
    "provision",
    "resolve_clients",
    "verify_client_cli",
]
