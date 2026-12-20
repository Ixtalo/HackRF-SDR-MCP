"""Config file formats of AI CLI clients: loading, validating and upserting the hackrf-sdr entry."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import json5
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from sdr_mcp.core.fs import atomic_write_json

SERVER_NAME = "hackrf-sdr"
SERVER_MODULE = "sdr_mcp.server"


class ConfigError(ValueError):
    """Raised when a client config file is missing, unparsable or invalid."""


class _EntryBase(BaseModel):
    model_config = ConfigDict(extra="allow")

    disabled: bool = False

    def full_command(self) -> str:
        """Return the complete command line as one string."""
        raise NotImplementedError

    @model_validator(mode="after")
    def _check_enabled_and_target(self) -> "_EntryBase":
        if self.disabled:
            raise ValueError("server is disabled (disabled: true)")
        if SERVER_MODULE not in self.full_command():
            raise ValueError(f"command does not target {SERVER_MODULE}: {self.full_command()}")
        return self


class OpencodeEntry(_EntryBase):
    """OpenCode ``mcp.servers.<name>`` entry (local command list)."""

    type: Literal["local"]
    command: list[str] = Field(min_length=1)
    environment: dict[str, str] = {}

    def full_command(self) -> str:
        return " ".join(self.command)


class StdioEntry(_EntryBase):
    """``mcpServers.<name>`` stdio entry (Antigravity, Claude Code)."""

    command: str = Field(min_length=1, pattern=r"\S")
    args: list[str] = []
    env: dict[str, str] = {}
    type: Literal["stdio"] | None = None

    def full_command(self) -> str:
        return " ".join([self.command, *self.args])


def _navigate(data: Any, keys: tuple[str, ...], path: Path) -> Any:
    dotted = ".".join(keys)
    if not isinstance(data, dict):
        raise ConfigError(f"{path} root must be a JSON object")
    node: Any = data
    for i, key in enumerate(keys):
        if not isinstance(node, dict) or key not in node:
            raise ConfigError(f"Missing {dotted} entry in {path}")
        node = node[key]
        if i < len(keys) - 1 and not isinstance(node, dict):
            raise ConfigError(f"'{'.'.join(keys[: i + 1])}' in {path} must be a JSON object")
    if not isinstance(node, dict):
        raise ConfigError(f"{dotted} must be an object")
    return node


def _load(
    path: Path,
    parse: Callable[[str], Any],
    keys: tuple[str, ...],
    model: type[_EntryBase],
    strip: tuple[str, ...] = (),
) -> Any:
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    try:
        data = parse(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"Failed to parse {path}: {exc}") from exc
    raw = {k: v for k, v in _navigate(data, keys, path).items() if k not in strip}
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        err = exc.errors()[0]
        loc = ".".join(str(p) for p in err["loc"])
        where = ".".join((*keys, loc)) if loc else ".".join(keys)
        raise ConfigError(f"{where}: {err['msg']}") from exc


@dataclass(frozen=True)
class OpencodeFormat:
    """OpenCode ``opencode.jsonc`` (JSONC, ``mcp.servers``)."""

    def load_entry(self, path: Path) -> OpencodeEntry:
        return _load(path, json5.loads, ("mcp", "servers", SERVER_NAME), OpencodeEntry)


@dataclass(frozen=True)
class McpServersFormat:
    """JSON file with a top-level ``mcpServers`` object."""

    stdio_type: bool

    def load_entry(self, path: Path) -> StdioEntry:
        strip = () if self.stdio_type else ("type",)
        return _load(path, json.loads, ("mcpServers", SERVER_NAME), StdioEntry, strip)

    def upsert(self, path: Path, name: str, entry: dict[str, Any]) -> Path:
        """Merge one server entry into the file atomically, preserving everything else."""
        data: dict[str, Any] = {}
        if path.exists():
            raw = path.read_text(encoding="utf-8")
            if raw.strip():
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
                if not isinstance(parsed, dict):
                    raise ValueError(f"Expected JSON object root in {path}")
                data = parsed
        servers = data.get("mcpServers")
        if servers is None:
            servers = {}
        elif not isinstance(servers, dict):
            raise ValueError(f"Expected 'mcpServers' to be a JSON object in {path}")
        data["mcpServers"] = {**servers, name: entry}
        return atomic_write_json(path, data)
