"""Unit tests for run_tool error mapping."""

import subprocess

import pytest

from sdr_mcp.hardware.process import ToolTimeout, run_tool


class TestRunTool:
    def test_success_passes_flags(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: dict[str, object] = {}

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            seen.update(kwargs)
            return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

        monkeypatch.setattr(subprocess, "run", fake_run)
        assert run_tool(["x"], 5, "x").stdout == "ok"
        assert seen == {"capture_output": True, "text": True, "timeout": 5, "check": False, "shell": False}

    def test_missing_binary_maps_to_runtime_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fail(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("x")

        monkeypatch.setattr(subprocess, "run", fail)
        with pytest.raises(RuntimeError, match="hackrf_sweep not found in PATH") as ei:
            run_tool(["hackrf_sweep"], 5, "hackrf_sweep")
        assert not isinstance(ei.value, ToolTimeout)

    def test_timeout_maps_to_tool_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fail(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(cmd=["x"], timeout=5)

        monkeypatch.setattr(subprocess, "run", fail)
        with pytest.raises(ToolTimeout, match="hackrf_transfer timed out"):
            run_tool(["x"], 5, "hackrf_transfer")
        assert issubclass(ToolTimeout, RuntimeError)
