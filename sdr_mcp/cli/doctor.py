"""Doctor orchestration: run all checks for the selected clients and render the results."""

import json
import shutil
from pathlib import Path

from rich.console import Console
from rich.table import Table

from sdr_mcp.cli.checks import check_cli_tools, check_hackrf_hardware, check_mcp_stdio
from sdr_mcp.clients.checks import check_client_config, verify_client_cli
from sdr_mcp.clients.registry import ClientSelection, resolve_clients
from sdr_mcp.core.result import CheckResult

_STATUS_STYLE = {"pass": "green", "warn": "yellow", "fail": "red"}


def run_doctor(
    selection: ClientSelection = "opencode",
    *,
    config_paths: dict[str, Path] | None = None,
    strict_hw: bool = False,
    skip_mcp: bool = False,
    verify_cli: bool = False,
) -> list[CheckResult]:
    """Run client config, CLI, HackRF hardware and MCP stdio checks for the selection."""
    paths = config_paths or {}
    specs = resolve_clients(selection)
    results = [check_client_config(spec, paths.get(spec.name)) for spec in specs]
    results.extend(check_cli_tools(specs))
    results.append(check_hackrf_hardware(strict=strict_hw))
    if not skip_mcp:
        results.append(check_mcp_stdio())
    if verify_cli:
        results.extend(
            verify_client_cli(spec) for spec in specs if shutil.which(spec.binaries[0]) is not None
        )
    return results


def render(results: list[CheckResult], as_json: bool = False) -> None:
    """Print results as a JSON array or a rich table."""
    if as_json:
        print(json.dumps([r.model_dump() for r in results], indent=2))
        return
    table = Table("Check", "Status", "Detail")
    for res in results:
        style = _STATUS_STYLE[res.status]
        table.add_row(res.name, f"[{style}]{res.status}[/{style}]", res.detail)
    Console().print(table)
