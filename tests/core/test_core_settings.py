"""Unit tests for environment-driven Settings in sdr_mcp.core.settings."""

from pathlib import Path

import pydantic_settings
import pytest
from pydantic import ValidationError

import sdr_mcp.core.settings as settings_mod
from sdr_mcp.core.settings import Settings

ENV_VARS = ("SDR_RUNS_ROOT", "SDR_RUN_DATE", "SDR_MAX_DISK_GIB")


@pytest.fixture(autouse=True)
def _clean_sdr_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


class TestSettingsBase:
    """Settings is a pydantic-settings model reading the SDR_ prefix."""

    def test_is_base_settings_with_sdr_prefix(self) -> None:
        assert issubclass(Settings, pydantic_settings.BaseSettings)
        assert Settings.model_config.get("env_prefix") == "SDR_"


class TestRunsRoot:
    """SDR_RUNS_ROOT controls the resolved runs directory."""

    def test_default_is_local_sdr_runs_resolved(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        assert Settings().runs_root == (tmp_path / "sdr_runs").resolve()

    def test_env_value_is_resolved(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("SDR_RUNS_ROOT", "./custom")
        assert Settings().runs_root == (tmp_path / "custom").resolve()

    def test_empty_env_falls_back_to_default(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("SDR_RUNS_ROOT", "")
        assert Settings().runs_root == (tmp_path / "sdr_runs").resolve()


class TestRunDate:
    """SDR_RUN_DATE pins the partition; unset or empty means rolling date."""

    def test_unset_means_none(self, tmp_path: Path) -> None:
        assert Settings(runs_root=tmp_path).run_date is None

    def test_empty_env_means_none(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SDR_RUN_DATE", "")
        assert Settings(runs_root=tmp_path).run_date is None

    def test_valid_env_pins_date(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SDR_RUN_DATE", "2026-12-18")
        settings = Settings(runs_root=tmp_path)
        assert settings.run_date == "2026-12-18"
        assert settings.effective_run_date == "2026-12-18"

    @pytest.mark.parametrize("bad_date", ["2026-02-30", "2026/12/18", "../escape", "20261218"])
    def test_invalid_env_is_rejected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_date: str
    ) -> None:
        monkeypatch.setenv("SDR_RUN_DATE", bad_date)
        with pytest.raises(ValidationError):
            Settings(runs_root=tmp_path)

    def test_effective_date_rolls_over_when_unpinned(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = Settings(runs_root=tmp_path)
        monkeypatch.setattr(settings_mod, "_today", lambda: "2026-12-18")
        assert settings.data_dir == (tmp_path / "2026-12-18").resolve()
        monkeypatch.setattr(settings_mod, "_today", lambda: "2026-12-19")
        assert settings.data_dir == (tmp_path / "2026-12-19").resolve()


class TestMaxDiskGib:
    """SDR_MAX_DISK_GIB is a float GiB quota exposed as max_disk_bytes."""

    def test_default_is_five_gib(self, tmp_path: Path) -> None:
        settings = Settings(runs_root=tmp_path)
        assert settings.max_disk_gib == 5.0
        assert settings.max_disk_bytes == 5 * 1024**3

    def test_env_float_is_converted_to_bytes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SDR_MAX_DISK_GIB", "0.5")
        settings = Settings(runs_root=tmp_path)
        assert settings.max_disk_gib == 0.5
        assert settings.max_disk_bytes == 512 * 1024**2

    @pytest.mark.parametrize("raw", ["abc", ""])
    def test_malformed_env_reports_variable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: str
    ) -> None:
        monkeypatch.setenv("SDR_MAX_DISK_GIB", raw)
        with pytest.raises(ValueError, match="SDR_MAX_DISK_GIB"):
            Settings(runs_root=tmp_path)

    def test_max_disk_bytes_kwarg_still_works(self, tmp_path: Path) -> None:
        settings = Settings(runs_root=tmp_path, max_disk_bytes=1024)
        assert settings.max_disk_bytes == 1024

    @pytest.mark.parametrize("bad", [0, -1])
    def test_non_positive_quota_is_rejected(self, tmp_path: Path, bad: int) -> None:
        with pytest.raises(ValidationError):
            Settings(runs_root=tmp_path, max_disk_bytes=bad)


class TestFrequencyBounds:
    """Frequency range validation is preserved."""

    def test_min_must_be_below_max(self, tmp_path: Path) -> None:
        with pytest.raises(ValidationError):
            Settings(runs_root=tmp_path, min_freq_mhz=500.0, max_freq_mhz=500.0)

    def test_frequency_outside_hardware_range_is_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ValidationError):
            Settings(runs_root=tmp_path, max_freq_mhz=7000.0)
