"""Unit tests for pure argv builders."""

from pathlib import Path

import pytest

from sdr_mcp.core.settings import Settings
from sdr_mcp.hardware.commands import build_capture_cmd, build_sweep_cmd
from sdr_mcp.hardware.models import CaptureRequest, SweepRequest


def _settings(tmp_path: Path, **kw: float) -> Settings:
    return Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18", **kw)


class TestBuildSweepCmd:
    def test_exact_argv(self, tmp_path: Path) -> None:
        req = SweepRequest(start_mhz=2400.0, stop_mhz=2408.0, bin_mhz=1.0)
        assert build_sweep_cmd(req, _settings(tmp_path)) == [
            "hackrf_sweep", "-f", "2400:2408", "-w", "1000000",
            "-a", "0", "-l", "16", "-g", "16", "-1",
        ]  # fmt: skip

    def test_fractional_range_floors_and_ceils(self, tmp_path: Path) -> None:
        req = SweepRequest(start_mhz=433.2, stop_mhz=433.8)
        assert build_sweep_cmd(req, _settings(tmp_path))[2] == "433:434"

    def test_stop_clamped_to_max_freq(self, tmp_path: Path) -> None:
        req = SweepRequest(start_mhz=5000.0, stop_mhz=6000.0)
        cmd = build_sweep_cmd(req, _settings(tmp_path, max_freq_mhz=5500.0))
        assert cmd[2] == "5000:5500"

    def test_start_clamped_to_min_freq(self, tmp_path: Path) -> None:
        req = SweepRequest(start_mhz=1.0, stop_mhz=50.0)
        cmd = build_sweep_cmd(req, _settings(tmp_path, min_freq_mhz=10.0))
        assert cmd[2] == "10:50"

    def test_collapsed_range_widens_by_one(self, tmp_path: Path) -> None:
        req = SweepRequest(start_mhz=5000.0, stop_mhz=5001.0)
        cmd = build_sweep_cmd(req, _settings(tmp_path, max_freq_mhz=5000.0))
        assert cmd[2] == "5000:5000"  # bounded by max_freq_mhz even after widening

    @pytest.mark.parametrize(("bin_mhz", "hz"), [(0.01, "10000"), (5.0, "5000000")])
    def test_bin_width(self, tmp_path: Path, bin_mhz: float, hz: str) -> None:
        req = SweepRequest(start_mhz=430.0, stop_mhz=440.0, bin_mhz=bin_mhz)
        assert build_sweep_cmd(req, _settings(tmp_path))[4] == hz

    def test_never_transmits(self, tmp_path: Path) -> None:
        cmd = build_sweep_cmd(SweepRequest(start_mhz=430.0, stop_mhz=440.0), _settings(tmp_path))
        assert "-t" not in cmd


class TestBuildCaptureCmd:
    def test_exact_argv_safe(self) -> None:
        req = CaptureRequest(center_mhz=433.92, sample_rate_mhz=8.0, seconds=2)
        assert build_capture_cmd(req, Path("/tmp/x.cs8")) == [
            "hackrf_transfer", "-r", "/tmp/x.cs8", "-f", "433920000", "-s", "8000000",
            "-n", "16000000", "-a", "0", "-l", "16", "-g", "16",
        ]  # fmt: skip

    def test_medium_gain(self) -> None:
        cmd = build_capture_cmd(CaptureRequest(center_mhz=100.0, gain_mode="medium"), Path("/x"))
        assert cmd[cmd.index("-l") + 1] == "24"
        assert cmd[cmd.index("-g") + 1] == "24"

    def test_never_transmits(self) -> None:
        assert "-t" not in build_capture_cmd(CaptureRequest(center_mhz=100.0), Path("/x"))
