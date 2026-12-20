"""Unit tests for HackRFRunner orchestration, settings, quota, and device lock."""

import json
import re
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from sdr_mcp.core.fs import get_dir_size_bytes
from sdr_mcp.core.settings import Settings
from sdr_mcp.hardware import HackRFRunner

SAMPLE_CSV = (
    "2026-12-18, 08:30:00, 2400000000, 2404000000, 1000000.0, 20, -78.0, -75.0, -45.0, -76.0\n"
    "2026-12-18, 08:30:00, 2404000000, 2408000000, 1000000.0, 20, -77.0, -74.0, -79.0, -78.0\n"
)


class TestSettingsAndPartitioning:
    """Verify date partitioning, traversal guards, and disk size accounting."""

    def test_default_run_date_and_data_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SDR_RUN_DATE", raising=False)
        settings = Settings(runs_root=tmp_path / "sdr_runs")
        assert settings.run_date is None
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", settings.effective_run_date)
        assert settings.data_dir == (tmp_path / "sdr_runs" / settings.effective_run_date).resolve()

    def test_default_runs_root_uses_local_sdr_runs(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("SDR_RUNS_ROOT", raising=False)
        monkeypatch.delenv("SDR_RUN_DATE", raising=False)
        monkeypatch.chdir(tmp_path)
        settings = Settings()
        assert settings.runs_root == (tmp_path / "sdr_runs").resolve()
        assert settings.data_dir == (tmp_path / "sdr_runs" / settings.effective_run_date).resolve()

    def test_relative_runs_root_resolves_cleanly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        settings = Settings(runs_root=Path("./sdr_runs"), run_date="2026-12-18")
        assert settings.runs_root == (tmp_path / "sdr_runs").resolve()
        assert settings.data_dir == (tmp_path / "sdr_runs" / "2026-12-18").resolve()

    @pytest.mark.parametrize(
        "bad_date",
        ["../escape", "../../etc", "/tmp/evil", "2026-13-45", "2026/12/18", "2026-02-30"],
    )
    def test_run_date_rejects_traversal_and_invalid_dates(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_date: str
    ) -> None:
        monkeypatch.setenv("SDR_RUN_DATE", bad_date)
        with pytest.raises((ValidationError, ValueError)):
            Settings(runs_root=tmp_path / "sdr_runs")

    def test_settings_rejects_invalid_quota_and_freq_order(self, tmp_path: Path) -> None:
        with pytest.raises((ValidationError, ValueError)):
            Settings(runs_root=tmp_path / "sdr_runs", max_disk_bytes=0)
        with pytest.raises((ValidationError, ValueError)):
            Settings(runs_root=tmp_path / "sdr_runs", min_freq_mhz=500.0, max_freq_mhz=500.0)

    def test_get_dir_size_bytes_ignores_symlinks(self, tmp_path: Path) -> None:
        runs_dir = tmp_path / "sdr_runs"
        runs_dir.mkdir()
        real_file = runs_dir / "data.bin"
        real_file.write_bytes(b"a" * 128)

        outside_file = tmp_path / "outside.bin"
        outside_file.write_bytes(b"b" * 4096)
        (runs_dir / "link.bin").symlink_to(outside_file)

        assert get_dir_size_bytes(runs_dir) == 128


class TestHackRFRunner:
    """Verify RX-only enforcement, run partitioning, and quota checks."""

    def test_sweep_uses_date_partition_and_no_tx_flag(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        runner = HackRFRunner(settings)
        calls: list[tuple[list[str], dict[str, object]]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, 0, stdout=SAMPLE_CSV, stderr="")

        monkeypatch.setattr(subprocess, "run", fake_run)
        res = runner.run_sweep(2400.0, 2408.0, seconds=1, bin_mhz=1.0)

        cmd, kwargs = calls[0]
        assert res["top_peaks"][0]["freq_mhz"] == 2402.0
        assert "-t" not in cmd
        assert kwargs.get("shell") is False
        assert (tmp_path / "sdr_runs" / "runs.db").exists()
        assert (tmp_path / "sdr_runs" / "2026-12-18" / res["run_id"] / "sweep.csv").exists()

    def test_sweep_fractional_mhz_does_not_collapse_range(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        runner = HackRFRunner(settings)
        cmds: list[list[str]] = []

        def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout=SAMPLE_CSV, stderr="")

        monkeypatch.setattr(subprocess, "run", fake_run)
        runner.run_sweep(433.2, 433.8, seconds=1, bin_mhz=1.0)

        freq_idx = cmds[0].index("-f") + 1
        assert cmds[0][freq_idx] == "433:434"

    @pytest.mark.parametrize(
        ("start_mhz", "stop_mhz"),
        [(440.0, 440.0), (440.0, 430.0), (0.5, 10.0), (5990.0, 6001.0)],
    )
    def test_sweep_rejects_invalid_frequency_order_and_bounds(
        self, tmp_path: Path, start_mhz: float, stop_mhz: float
    ) -> None:
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        runner = HackRFRunner(settings)
        with pytest.raises((ValidationError, ValueError)):
            runner.run_sweep(start_mhz, stop_mhz, seconds=1)

    def test_sweep_rejects_when_quota_exceeded_without_deleting_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        runs_dir = tmp_path / "sdr_runs"
        settings = Settings(runs_root=runs_dir, run_date="2026-12-18", max_disk_bytes=1024)
        runner = HackRFRunner(settings)
        existing_file = settings.data_dir / "existing.bin"
        existing_file.write_bytes(b"x" * 2048)

        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *_a, **_kw: pytest.fail("subprocess.run must not execute when quota exceeded"),
        )
        with pytest.raises(RuntimeError, match="quota exceeded"):
            runner.run_sweep(430.0, 440.0, seconds=1)

        assert existing_file.exists()

    def test_sweep_rejects_seconds_above_configured_limit(self, tmp_path: Path) -> None:
        settings = Settings(
            runs_root=tmp_path / "sdr_runs",
            run_date="2026-12-18",
            max_sweep_seconds=5,
        )
        runner = HackRFRunner(settings)
        with pytest.raises(ValueError, match="max_sweep_seconds"):
            runner.run_sweep(430.0, 440.0, seconds=6)

    @pytest.mark.parametrize(
        "exc",
        [
            FileNotFoundError("hackrf_sweep"),
            subprocess.TimeoutExpired(cmd=["hackrf_sweep"], timeout=5),
        ],
    )
    def test_sweep_handles_missing_binary_and_timeout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exc: Exception
    ) -> None:
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        runner = HackRFRunner(settings)

        def fail_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            raise exc

        monkeypatch.setattr(subprocess, "run", fail_run)
        with pytest.raises(RuntimeError):
            runner.run_sweep(430.0, 440.0, seconds=1)

    def test_capture_iq_rx_only_flags_and_metadata(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        runner = HackRFRunner(settings)
        calls: list[tuple[list[str], dict[str, object]]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append((cmd, kwargs))
            iq_file = Path(cmd[cmd.index("-r") + 1])
            iq_file.write_bytes(b"\x00\x01" * 16)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="capture ok")

        monkeypatch.setattr(subprocess, "run", fake_run)
        res = runner.capture_iq(center_mhz=1.0, sample_rate_mhz=8.0, seconds=1, gain_mode="safe")

        cmd, kwargs = calls[0]
        assert cmd[0] == "hackrf_transfer"
        assert "-r" in cmd
        assert "-t" not in cmd
        assert cmd[cmd.index("-a") + 1] == "0"
        assert kwargs.get("shell") is False
        assert res["ok"] is True
        assert res["bytes"] == 32
        assert (Path(res["file"]).parent / "meta.json").exists()

        stored = runner.get_run(res["run_id"])
        assert stored is not None
        assert stored["start_mhz"] >= 0.0
        assert json.loads((Path(res["file"]).parent / "meta.json").read_text(encoding="utf-8"))["ok"] is True

    def test_capture_rejects_when_quota_exceeded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = Settings(
            runs_root=tmp_path / "sdr_runs",
            run_date="2026-12-18",
            max_disk_bytes=512,
        )
        runner = HackRFRunner(settings)
        sentinel = settings.data_dir / "keep_me.bin"
        sentinel.write_bytes(b"k" * 100)

        monkeypatch.setattr(
            subprocess,
            "run",
            lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
        )
        with pytest.raises(RuntimeError, match="quota exceeded"):
            runner.capture_iq(center_mhz=433.92, sample_rate_mhz=8.0, seconds=1)

        assert sentinel.exists()

    def test_capture_rejects_invalid_sample_rate_and_bounds(self, tmp_path: Path) -> None:
        settings = Settings(
            runs_root=tmp_path / "sdr_runs",
            run_date="2026-12-18",
            max_capture_seconds=3,
        )
        runner = HackRFRunner(settings)
        with pytest.raises((ValidationError, ValueError)):
            runner.capture_iq(center_mhz=433.92, sample_rate_mhz=5.0, seconds=1)
        with pytest.raises((ValidationError, ValueError)):
            runner.capture_iq(center_mhz=0.5, sample_rate_mhz=8.0, seconds=1)
        with pytest.raises((ValidationError, ValueError)):
            runner.capture_iq(center_mhz=6005.0, sample_rate_mhz=8.0, seconds=1)
        with pytest.raises(ValueError, match="max_capture_seconds"):
            runner.capture_iq(center_mhz=433.92, sample_rate_mhz=8.0, seconds=4)

    def test_safe_run_dir_and_get_run_reject_traversal(self, tmp_path: Path) -> None:
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        runner = HackRFRunner(settings)
        with pytest.raises(ValueError, match="Invalid run_id"):
            runner._safe_run_dir("../bad")
        with pytest.raises(ValueError, match="Invalid run_id"):
            runner.get_run("../etc/passwd")

    def test_get_status_list_runs_get_run(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        runner = HackRFRunner(settings)

        def fake_info(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("hackrf_info")

        monkeypatch.setattr(subprocess, "run", fake_info)
        status = runner.get_status()
        assert status["ok"] is False
        assert status["rx_only"] is True
        assert "not found" in status["info"]
        assert "disk_used_mib" in status
        assert "disk_quota_gib" in status
        assert "ramdisk_used_mib" not in status
        assert "ramdisk_quota_gib" not in status

        monkeypatch.setattr(
            subprocess,
            "run",
            lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout=SAMPLE_CSV, stderr=""),
        )
        sweep = runner.run_sweep(2400.0, 2408.0, seconds=1)
        runs = runner.list_runs(limit=5)
        assert any(r["run_id"] == sweep["run_id"] for r in runs)
        fetched = runner.get_run(sweep["run_id"])
        assert fetched is not None
        assert fetched["run_id"] == sweep["run_id"]


class TestSweepBinWidthBounds:
    """Verify bin_mhz matches hackrf_sweep -w limits (2445 Hz to 5 MHz)."""

    @pytest.mark.parametrize("bin_mhz", [5.1, 10.0, 20.0, 0.002])
    def test_rejects_bin_width_outside_hackrf_sweep_limits(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bin_mhz: float
    ) -> None:
        runner = HackRFRunner(Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18"))
        monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("must not run"))
        with pytest.raises((ValidationError, ValueError)):
            runner.run_sweep(430.0, 440.0, seconds=1, bin_mhz=bin_mhz)

    @pytest.mark.parametrize(("bin_mhz", "expected_hz"), [(0.01, "10000"), (5.0, "5000000")])
    def test_accepts_fine_and_max_bin_width(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        bin_mhz: float,
        expected_hz: str,
    ) -> None:
        runner = HackRFRunner(Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18"))
        cmds: list[list[str]] = []

        def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout=SAMPLE_CSV, stderr="")

        monkeypatch.setattr(subprocess, "run", fake_run)
        runner.run_sweep(430.0, 440.0, seconds=1, bin_mhz=bin_mhz)
        assert cmds[0][cmds[0].index("-w") + 1] == expected_hz


class TestRunDateRolloverAndCentralStore:
    """Verify per-run date partitioning and a single runs.db across days."""

    def test_data_dir_follows_current_date_when_not_pinned(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import sdr_mcp.core.settings as config_mod

        monkeypatch.delenv("SDR_RUN_DATE", raising=False)
        monkeypatch.setattr(config_mod, "_today", lambda: "2026-12-18")
        runner = HackRFRunner(Settings(runs_root=tmp_path / "sdr_runs"))
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout=SAMPLE_CSV, stderr=""),
        )
        first = runner.run_sweep(2400.0, 2408.0, seconds=1)

        monkeypatch.setattr(config_mod, "_today", lambda: "2026-12-19")
        second = runner.run_sweep(2400.0, 2408.0, seconds=1)

        root = tmp_path / "sdr_runs"
        assert (root / "2026-12-18" / first["run_id"]).is_dir()
        assert (root / "2026-12-19" / second["run_id"]).is_dir()
        listed = {r["run_id"] for r in runner.list_runs(limit=10)}
        assert {first["run_id"], second["run_id"]} <= listed
        assert runner.get_run(first["run_id"]) is not None

    def test_pinned_run_date_is_kept(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        import sdr_mcp.core.settings as config_mod

        monkeypatch.setattr(config_mod, "_today", lambda: "2026-12-19")
        settings = Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18")
        assert settings.effective_run_date == "2026-12-18"
        assert settings.data_dir.name == "2026-12-18"

    def test_imports_legacy_per_day_databases_idempotently(self, tmp_path: Path) -> None:
        from sdr_mcp.core.storage import RunStore

        root = tmp_path / "sdr_runs"
        legacy = RunStore(root / "2026-12-01" / "runs.db")
        legacy.save_run(run_id="sweep_legacy1", run_type="sweep", summary={"x": 1})

        settings = Settings(runs_root=root, run_date="2026-12-18")
        HackRFRunner(settings)
        runner = HackRFRunner(settings)

        runs = runner.list_runs(limit=50)
        assert [r["run_id"] for r in runs].count("sweep_legacy1") == 1
        assert runner.get_run("sweep_legacy1") is not None
        assert (root / "2026-12-01" / "runs.db").exists()


class TestDeviceLock:
    """Verify concurrent hardware access is rejected instead of colliding on USB."""

    def test_sweep_and_capture_fail_fast_when_device_busy(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        runner = HackRFRunner(Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18"))
        monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("must not run"))
        assert runner._device_lock.acquire(blocking=False)
        try:
            with pytest.raises(RuntimeError, match="busy"):
                runner.run_sweep(430.0, 440.0, seconds=1)
            with pytest.raises(RuntimeError, match="busy"):
                runner.capture_iq(center_mhz=433.92, sample_rate_mhz=2.0, seconds=1)
            status = runner.get_status()
            assert status["ok"] is False
            assert "busy" in status["info"]
        finally:
            runner._device_lock.release()

    def test_lock_released_after_failure(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        runner = HackRFRunner(Settings(runs_root=tmp_path / "sdr_runs", run_date="2026-12-18"))

        def fail_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("hackrf_sweep")

        monkeypatch.setattr(subprocess, "run", fail_run)
        with pytest.raises(RuntimeError, match="not found"):
            runner.run_sweep(430.0, 440.0, seconds=1)
        assert not runner._device_lock.locked()


class TestSettingsEnvParsing:
    """Verify clear errors for malformed environment overrides."""

    def test_invalid_max_disk_gib_env_reports_variable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SDR_MAX_DISK_GIB", "abc")
        with pytest.raises(ValueError, match="SDR_MAX_DISK_GIB"):
            Settings(runs_root=tmp_path / "sdr_runs")
