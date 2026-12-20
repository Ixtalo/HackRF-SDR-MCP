"""Tests for sdr_mcp.cli.checks (CLI tools, hardware probe, MCP stdio smoke)."""

import subprocess
import sys
from pathlib import Path

import pytest

from sdr_mcp.cli.checks import (
    EXPECTED_MCP_TOOLS,
    check_cli_tools,
    check_hackrf_hardware,
    check_mcp_stdio,
)
from sdr_mcp.clients.registry import resolve_clients


def _which(name: str) -> str:
    return f"/usr/bin/{name}"


HACKRF = {"cli:hackrf_info", "cli:hackrf_sweep", "cli:hackrf_transfer"}


class TestCliTools:
    def test_all_present_pass(self) -> None:
        results = check_cli_tools(resolve_clients("opencode"), which_fn=_which)
        assert len(results) == 4
        assert all(r.status == "pass" for r in results)

    def test_missing_binaries_fail(self) -> None:
        def fake_which(name: str) -> str | None:
            return None if name in {"opencode", "hackrf_sweep"} else _which(name)

        results = {r.name: r for r in check_cli_tools(resolve_clients("opencode"), which_fn=fake_which)}
        assert results["cli:opencode"].status == "fail"
        assert results["cli:hackrf_sweep"].status == "fail"
        assert results["cli:hackrf_info"].status == "pass"

    @pytest.mark.parametrize(
        "selection,extra",
        [
            ("agy", {"cli:agy"}),
            ("claude", {"cli:claude"}),
            ("both", {"cli:opencode", "cli:agy"}),
            ("all", {"cli:opencode", "cli:agy", "cli:claude"}),
        ],
    )
    def test_selection_checks_expected_binaries(self, selection: str, extra: set[str]) -> None:
        results = check_cli_tools(resolve_clients(selection), which_fn=_which)
        assert {r.name for r in results} == HACKRF | extra

    def test_order_preserved_and_deduplicated(self) -> None:
        specs = resolve_clients("opencode") + resolve_clients("all")
        names = [r.name for r in check_cli_tools(specs, which_fn=_which)]
        assert names == [
            "cli:hackrf_info",
            "cli:hackrf_sweep",
            "cli:hackrf_transfer",
            "cli:opencode",
            "cli:agy",
            "cli:claude",
        ]


class TestHardware:
    def test_success_passes(self) -> None:
        def fake_run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout="Found HackRF\nBoard ID Number: 2 (HackRF One)\nSerial number: 1\n", stderr=""
            )

        res = check_hackrf_hardware(strict=True, run_fn=fake_run)
        assert res.status == "pass"
        assert "HackRF One" in res.detail

    @pytest.mark.parametrize("strict,expected", [(False, "warn"), (True, "fail")])
    def test_nonzero_respects_strict(self, strict: bool, expected: str) -> None:
        def fake_run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="No HackRF boards found.")

        assert check_hackrf_hardware(strict=strict, run_fn=fake_run).status == expected

    def test_missing_binary_always_fails(self) -> None:
        def fake_run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("hackrf_info")

        assert check_hackrf_hardware(strict=False, run_fn=fake_run).status == "fail"
        assert check_hackrf_hardware(strict=True, run_fn=fake_run).status == "fail"

    @pytest.mark.parametrize("strict,expected", [(False, "warn"), (True, "fail")])
    def test_timeout_respects_strict(self, strict: bool, expected: str) -> None:
        def fake_run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(cmd=["hackrf_info"], timeout=10)

        assert check_hackrf_hardware(strict=strict, run_fn=fake_run).status == expected


class TestMcpStdio:
    def test_lists_expected_tools_without_creating_runs_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root = tmp_path / "no_side_effects" / "sdr_runs"
        monkeypatch.setenv("SDR_RUNS_ROOT", str(root))
        res = check_mcp_stdio(command=[sys.executable, "-m", "sdr_mcp.server"], timeout_s=15.0)
        assert res.status == "pass"
        for tool in EXPECTED_MCP_TOOLS:
            assert tool in res.detail
        assert not root.exists()

    def test_missing_and_unexpected_tools_fail(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def fake_probe(_cmd: list[str]) -> list[str]:
            return ["get_sdr_status", "transmit"]

        monkeypatch.setattr("sdr_mcp.cli.checks._probe_mcp_stdio", fake_probe)
        res = check_mcp_stdio(command=["x"])
        assert res.status == "fail"
        assert "missing=" in res.detail
        assert "unexpected=['transmit']" in res.detail

    def test_handshake_failure_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def boom(_cmd: list[str]) -> list[str]:
            raise RuntimeError("no server")

        monkeypatch.setattr("sdr_mcp.cli.checks._probe_mcp_stdio", boom)
        res = check_mcp_stdio(command=["x"])
        assert res.status == "fail"
        assert "no server" in res.detail
