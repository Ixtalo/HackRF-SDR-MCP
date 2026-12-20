"""Minimal stdio MCP server exposing RX-only HackRF One tools."""

import sys
from collections.abc import AsyncIterator
from functools import cache
from io import TextIOWrapper
from typing import Literal

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.stdio import stdio_server

from sdr_mcp.hardware import HackRFRunner

mcp = FastMCP("hackrf-sdr-rx")


@cache
def _get_runner() -> HackRFRunner:
    """Lazily initialize HackRFRunner on first tool invocation."""
    return HackRFRunner()


@mcp.tool()
def get_sdr_status() -> dict:
    """Check HackRF One status, RX-only mode, disk usage, and recent runs."""
    return _get_runner().get_status()


@mcp.tool()
def run_sweep(
    start_mhz: float,
    stop_mhz: float,
    seconds: int = 3,
    bin_mhz: float = 1.0,
    snr_threshold_db: float | None = None,
) -> dict:
    """Run a passive hackrf_sweep and return noise floor, threshold, and peaks.

    bin_mhz must be within 0.0025-5.0 MHz. snr_threshold_db defaults to the server setting (10 dB).
    """
    return _get_runner().run_sweep(
        start_mhz=start_mhz,
        stop_mhz=stop_mhz,
        seconds=seconds,
        bin_mhz=bin_mhz,
        snr_threshold_db=snr_threshold_db,
    )


@mcp.tool()
def capture_iq(
    center_mhz: float,
    sample_rate_mhz: float = 8.0,
    seconds: int = 2,
    gain_mode: Literal["safe", "medium"] = "safe",
) -> dict:
    """Record passive RX IQ samples (.cs8) to ./sdr_runs under the disk quota (SDR_MAX_DISK_GIB)."""
    return _get_runner().capture_iq(
        center_mhz=center_mhz,
        sample_rate_mhz=sample_rate_mhz,
        seconds=seconds,
        gain_mode=gain_mode,
    )


@mcp.tool()
def list_runs(limit: int = 10) -> list[dict]:
    """List recent sweep and IQ capture summaries."""
    return _get_runner().list_runs(limit=limit)


@mcp.tool()
def get_run(run_id: str) -> dict | None:
    """Fetch a stored run summary by run_id."""
    return _get_runner().get_run(run_id=run_id)


async def _skip_blank_lines(lines: AsyncIterator[str]) -> AsyncIterator[str]:
    """Drop stray blank lines some MCP clients send on stdin as keepalives.

    mcp.server.stdio tries to JSON-parse every line unconditionally, so a lone
    "\\n" crashes JSONRPCMessage validation (see
    https://github.com/modelcontextprotocol/python-sdk/issues/2066).
    """
    async for line in lines:
        if line.strip():
            yield line


async def _run_stdio() -> None:
    stdin = anyio.wrap_file(TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace"))
    async with stdio_server(stdin=_skip_blank_lines(stdin)) as (read_stream, write_stream):
        await mcp._mcp_server.run(
            read_stream,
            write_stream,
            mcp._mcp_server.create_initialization_options(),
        )


def main() -> None:
    """Run the stdio MCP server."""
    anyio.run(_run_stdio)


if __name__ == "__main__":
    main()
