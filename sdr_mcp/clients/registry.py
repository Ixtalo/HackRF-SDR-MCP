"""Registry of supported AI CLI clients (data-driven; formats carry the differences)."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sdr_mcp.clients.formats import McpServersFormat, OpencodeFormat

ClientSelection = Literal["opencode", "agy", "claude", "both", "all"]


@dataclass(frozen=True)
class ClientSpec:
    """Static description of one AI CLI client."""

    name: str
    binaries: tuple[str, ...]
    check_name: str
    default_config: Callable[[], Path]
    fmt: OpencodeFormat | McpServersFormat
    verify_cmd: tuple[str, ...]
    verify_timeout_s: float = 30
    # True: server missing from verify output is a failure (no sign-in/approval step can explain it).
    verify_required: bool = False
    provisions: bool = False


OPENCODE = ClientSpec(
    name="opencode",
    binaries=("opencode",),
    check_name="opencode_config",
    default_config=lambda: Path("opencode.jsonc"),
    fmt=OpencodeFormat(),
    verify_cmd=("opencode", "debug", "config"),
    verify_required=True,
)
AGY = ClientSpec(
    name="agy",
    binaries=("agy",),
    check_name="agy_mcp_config",
    default_config=lambda: Path.home() / ".gemini" / "config" / "mcp_config.json",
    fmt=McpServersFormat(stdio_type=False),
    verify_cmd=("agy", "mcp", "list"),
    provisions=True,
)
CLAUDE = ClientSpec(
    name="claude",
    binaries=("claude",),
    check_name="claude_mcp_config",
    default_config=lambda: Path(".mcp.json"),
    fmt=McpServersFormat(stdio_type=True),
    verify_cmd=("claude", "mcp", "list"),
)

CLIENTS: dict[str, ClientSpec] = {s.name: s for s in (OPENCODE, AGY, CLAUDE)}
ALIASES: dict[str, tuple[str, ...]] = {"both": ("opencode", "agy"), "all": tuple(CLIENTS)}


def resolve_clients(selection: str) -> list[ClientSpec]:
    """Expand a client name or alias into specs."""
    names = ALIASES.get(selection) or ((selection,) if selection in CLIENTS else None)
    if names is None:
        raise ValueError(f"Unknown client selection: {selection!r}")
    return [CLIENTS[n] for n in names]
