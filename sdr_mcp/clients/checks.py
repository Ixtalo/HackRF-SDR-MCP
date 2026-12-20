"""Config validation, CLI verification and provisioning for registered clients."""

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sdr_mcp.clients.formats import SERVER_NAME, ConfigError, McpServersFormat
from sdr_mcp.clients.registry import ClientSpec
from sdr_mcp.core.result import CheckResult

_VERIFY_HINT = "run '{bin}' to sign in, approve project MCP servers and verify with '/mcp'"


def check_client_config(spec: ClientSpec, path: Path | None = None) -> CheckResult:
    """Validate the client's config file for the hackrf-sdr entry."""
    target = path if path is not None else spec.default_config()
    try:
        entry = spec.fmt.load_entry(target)
    except ConfigError as exc:
        return CheckResult(name=spec.check_name, status="fail", detail=str(exc))
    return CheckResult(
        name=spec.check_name,
        status="pass",
        detail=f"{target} -> {SERVER_NAME} ({entry.full_command()})",
    )


def verify_client_cli(
    spec: ClientSpec,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> CheckResult:
    """Ask the client CLI itself whether it loaded the hackrf-sdr server (bounded timeout)."""
    name = f"{spec.name}_cli"
    hint = _VERIFY_HINT.format(bin=spec.binaries[0])
    try:
        proc = run_fn(
            list(spec.verify_cmd),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=spec.verify_timeout_s,
            check=False,
        )
    except FileNotFoundError:
        return CheckResult(name=name, status="warn", detail=f"{spec.binaries[0]} not found in PATH")
    except subprocess.TimeoutExpired:
        return CheckResult(name=name, status="warn", detail=f"{' '.join(spec.verify_cmd)} timed out; {hint}")
    if SERVER_NAME in (proc.stdout or ""):
        return CheckResult(name=name, status="pass", detail=f"loaded {SERVER_NAME}")
    status = "fail" if spec.verify_required else "warn"
    return CheckResult(name=name, status=status, detail=f"{SERVER_NAME} not listed; {hint}")


def build_server_entry(
    repo_root: Path,
    runs_root: Path | None = None,
    max_disk_gib: str = "5.0",
) -> dict[str, Any]:
    """Build the stdio server entry (poetry-run launcher) for HackRF-SDR-MCP."""
    root = repo_root.resolve()
    runs = (runs_root if runs_root is not None else root / "sdr_runs").resolve()
    return {
        "command": "poetry",
        "args": ["--directory", str(root), "run", "python", "-m", "sdr_mcp.server"],
        "env": {"SDR_RUNS_ROOT": str(runs), "SDR_MAX_DISK_GIB": max_disk_gib},
    }


def provision(
    spec: ClientSpec,
    repo_root: Path,
    config_path: Path | None = None,
    **entry_kwargs: Any,
) -> Path | None:
    """Write the server entry into the client's config; None if the client is not provisioned."""
    if not spec.provisions or not isinstance(spec.fmt, McpServersFormat):
        return None
    target = config_path if config_path is not None else spec.default_config()
    return spec.fmt.upsert(target, SERVER_NAME, build_server_entry(repo_root, **entry_kwargs))
