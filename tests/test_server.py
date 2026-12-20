"""Unit tests for the thin FastMCP tool layer in sdr_mcp.server."""

import asyncio
import importlib
from pathlib import Path
from typing import Any

import pytest

import sdr_mcp.server as server_mod


class FakeRunner:
    """Record keyword arguments forwarded by MCP tools."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def run_sweep(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("run_sweep", kwargs))
        return {"ok": True}

    def capture_iq(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("capture_iq", kwargs))
        return {"ok": True}

    def list_runs(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("list_runs", kwargs))
        return []

    def get_run(self, **kwargs: Any) -> dict[str, Any] | None:
        self.calls.append(("get_run", kwargs))
        return None


class TestServerTools:
    """Verify tools forward arguments and respect configured defaults."""

    @pytest.fixture
    def fake_runner(self, monkeypatch: pytest.MonkeyPatch) -> FakeRunner:
        runner = FakeRunner()
        monkeypatch.setattr(server_mod, "_get_runner", lambda: runner)
        return runner

    def test_run_sweep_defaults_snr_threshold_to_none(self, fake_runner: FakeRunner) -> None:
        server_mod.run_sweep(start_mhz=88.0, stop_mhz=108.0)
        name, kwargs = fake_runner.calls[0]
        assert name == "run_sweep"
        assert kwargs["snr_threshold_db"] is None

    def test_run_sweep_forwards_explicit_values(self, fake_runner: FakeRunner) -> None:
        server_mod.run_sweep(start_mhz=88.0, stop_mhz=108.0, seconds=5, bin_mhz=0.1, snr_threshold_db=7.0)
        assert fake_runner.calls[0][1] == {
            "start_mhz": 88.0,
            "stop_mhz": 108.0,
            "seconds": 5,
            "bin_mhz": 0.1,
            "snr_threshold_db": 7.0,
        }

    def test_capture_list_and_get_forward(self, fake_runner: FakeRunner) -> None:
        server_mod.capture_iq(center_mhz=433.92, sample_rate_mhz=2.0, seconds=1, gain_mode="medium")
        server_mod.list_runs(limit=3)
        server_mod.get_run(run_id="sweep_abc")
        assert [c[0] for c in fake_runner.calls] == ["capture_iq", "list_runs", "get_run"]
        assert fake_runner.calls[0][1]["gain_mode"] == "medium"
        assert fake_runner.calls[1][1] == {"limit": 3}
        assert fake_runner.calls[2][1] == {"run_id": "sweep_abc"}


class TestSkipBlankLines:
    """Verify the stdio blank-line filter used to work around client keepalive newlines."""

    @staticmethod
    async def _collect(lines: list[str]) -> list[str]:
        async def fake_stream():
            for line in lines:
                yield line

        return [line async for line in server_mod._skip_blank_lines(fake_stream())]

    def test_drops_blank_and_whitespace_only_lines(self) -> None:
        lines = ['{"a": 1}\n', "\n", "   \n", '{"b": 2}\n']
        result = asyncio.run(self._collect(lines))
        assert result == ['{"a": 1}\n', '{"b": 2}\n']

    def test_passes_through_when_no_blank_lines(self) -> None:
        lines = ['{"a": 1}\n', '{"b": 2}\n']
        result = asyncio.run(self._collect(lines))
        assert result == lines


class TestServerLazyImport:
    """Verify sdr_mcp.server avoids filesystem side effects on import."""

    def test_server_import_does_not_create_runs_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        nonexistent_root = tmp_path / "missing_parent" / "sdr_runs"
        monkeypatch.setenv("SDR_RUNS_ROOT", str(nonexistent_root))
        monkeypatch.setenv("SDR_RUN_DATE", "2026-12-18")

        import sdr_mcp.server as server_mod

        server_mod = importlib.reload(server_mod)
        assert server_mod.mcp.name == "hackrf-sdr-rx"
        assert not nonexistent_root.exists()
