"""Environment checks: CLI binaries, HackRF hardware, live MCP stdio handshake."""

import asyncio
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from typing import Literal

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from sdr_mcp.clients.registry import ClientSpec
from sdr_mcp.core.result import CheckResult
from sdr_mcp.hardware.probe import probe_hackrf_info

EXPECTED_MCP_TOOLS: tuple[str, ...] = (
    "get_sdr_status",
    "run_sweep",
    "capture_iq",
    "list_runs",
    "get_run",
)
HACKRF_CLI_TOOLS: tuple[str, ...] = ("hackrf_info", "hackrf_sweep", "hackrf_transfer")


def check_cli_tools(
    specs: list[ClientSpec],
    which_fn: Callable[[str], str | None] = shutil.which,
) -> list[CheckResult]:
    """Check that HackRF tools and the selected clients' binaries are in PATH."""
    tools = dict.fromkeys((*HACKRF_CLI_TOOLS, *(b for spec in specs for b in spec.binaries)))
    results: list[CheckResult] = []
    for tool in tools:
        resolved = which_fn(tool)
        if resolved:
            results.append(CheckResult(name=f"cli:{tool}", status="pass", detail=resolved))
        else:
            results.append(CheckResult(name=f"cli:{tool}", status="fail", detail=f"{tool} not found in PATH"))
    return results


def check_hackrf_hardware(
    strict: bool = False,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> CheckResult:
    """Probe HackRF One USB visibility via hackrf_info."""
    hint = "Connect HackRF One, check host plugdev/udev rule (53-hackrf.rules), or reopen DevContainer."
    probe = probe_hackrf_info(run_fn=run_fn)
    soft_status: Literal["warn", "fail"] = "fail" if strict else "warn"

    if probe.status == "missing":
        return CheckResult(name="hackrf_hardware", status="fail", detail=probe.output)

    if probe.status == "ok":
        lines = [line.strip() for line in probe.output.splitlines() if line.strip()]
        interesting = [
            line for line in lines if "Board ID" in line or "Serial" in line or "Found HackRF" in line
        ]
        summary = " | ".join(interesting) if interesting else "HackRF One detected"
        return CheckResult(name="hackrf_hardware", status="pass", detail=summary)

    sep = ". " if probe.status == "timeout" else " - "
    return CheckResult(name="hackrf_hardware", status=soft_status, detail=f"{probe.output}{sep}{hint}")


async def _probe_mcp_stdio(command: list[str]) -> list[str]:
    params = StdioServerParameters(command=command[0], args=command[1:], env=dict(os.environ))
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools_resp = await session.list_tools()
            return sorted(tool.name for tool in tools_resp.tools)


def check_mcp_stdio(command: list[str] | None = None, timeout_s: float = 15.0) -> CheckResult:
    """Perform a live stdio MCP handshake and verify the exposed RX-only tool set."""
    cmd = command or [sys.executable, "-m", "sdr_mcp.server"]
    try:
        discovered = asyncio.run(asyncio.wait_for(_probe_mcp_stdio(cmd), timeout=timeout_s))
    except Exception as exc:
        return CheckResult(name="mcp_stdio", status="fail", detail=f"MCP stdio handshake failed: {exc}")

    missing = sorted(set(EXPECTED_MCP_TOOLS) - set(discovered))
    unexpected = sorted(set(discovered) - set(EXPECTED_MCP_TOOLS))
    if missing or unexpected:
        parts = ([f"missing={missing}"] if missing else []) + (
            [f"unexpected={unexpected}"] if unexpected else []
        )
        return CheckResult(
            name="mcp_stdio", status="fail", detail=f"Unexpected MCP tools ({', '.join(parts)})"
        )

    return CheckResult(
        name="mcp_stdio",
        status="pass",
        detail=f"Verified {len(discovered)} RX-only tools: {', '.join(discovered)}",
    )
