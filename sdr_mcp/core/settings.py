"""Configuration and safety boundaries for RX-only HackRF One MCP server."""

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_RUNS_ROOT = "./sdr_runs"
BYTES_PER_GIB = 1024**3


def _today() -> str:
    """Return the current local date as YYYY-MM-DD."""
    return datetime.now().strftime("%Y-%m-%d")


class Settings(BaseSettings):
    """Runtime settings targeting ./sdr_runs/YYYY-MM-DD.

    Values are read from environment variables prefixed with SDR_ (e.g. SDR_RUNS_ROOT).
    If run_date is None, the partition follows the current date on every access,
    so a long-running server rolls over at midnight. SDR_RUN_DATE pins the date.
    """

    model_config = SettingsConfigDict(env_prefix="SDR_")

    runs_root: Path = Field(default=DEFAULT_RUNS_ROOT, validate_default=True)
    run_date: str | None = None
    min_freq_mhz: float = Field(default=1.0, ge=1.0, le=6000.0)
    max_freq_mhz: float = Field(default=6000.0, ge=1.0, le=6000.0)
    max_sweep_seconds: int = Field(default=30, ge=1, le=60)
    max_capture_seconds: int = Field(default=10, ge=1, le=30)
    max_disk_gib: float = Field(default=5.0, gt=0)
    default_snr_threshold_db: float = Field(default=10.0, ge=1.0, le=60.0)
    subprocess_timeout_s: int = Field(default=30, ge=5, le=120)

    @model_validator(mode="before")
    @classmethod
    def _max_disk_bytes_kwarg(cls, data: Any) -> Any:
        """Accept the legacy max_disk_bytes kwarg by converting it to max_disk_gib."""
        if not isinstance(data, dict) or "max_disk_bytes" not in data:
            return data
        data = dict(data)
        raw = data.pop("max_disk_bytes")
        if isinstance(raw, bool) or not isinstance(raw, int | float) or raw < 1:
            raise ValueError("max_disk_bytes must be a positive integer")
        data["max_disk_gib"] = raw / BYTES_PER_GIB
        return data

    @field_validator("max_disk_gib", mode="before")
    @classmethod
    def _parse_max_disk_gib(cls, v: Any) -> Any:
        """Report malformed SDR_MAX_DISK_GIB input with the variable name."""
        if isinstance(v, str):
            try:
                return float(v)
            except ValueError as exc:
                raise ValueError(f"SDR_MAX_DISK_GIB must be a number, got {v!r}") from exc
        return v

    @field_validator("runs_root", mode="before")
    @classmethod
    def _default_empty_runs_root(cls, v: Any) -> Any:
        """Treat an empty SDR_RUNS_ROOT as unset."""
        if v is None or (isinstance(v, str) and not v.strip()):
            return DEFAULT_RUNS_ROOT
        return v

    @field_validator("runs_root")
    @classmethod
    def _resolve_runs_root(cls, v: Path) -> Path:
        return v.resolve()

    @field_validator("run_date", mode="before")
    @classmethod
    def _empty_run_date_is_none(cls, v: Any) -> Any:
        """Treat an empty SDR_RUN_DATE as unset."""
        if isinstance(v, str) and not v:
            return None
        return v

    @field_validator("run_date")
    @classmethod
    def _validate_run_date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not DATE_RE.fullmatch(v):
            raise ValueError("run_date must match YYYY-MM-DD")
        datetime.strptime(v, "%Y-%m-%d")
        return v

    @model_validator(mode="after")
    def _validate_freq_bounds(self) -> "Settings":
        if self.min_freq_mhz >= self.max_freq_mhz:
            raise ValueError("min_freq_mhz must be less than max_freq_mhz")
        return self

    @property
    def max_disk_bytes(self) -> int:
        """Return the disk quota in bytes."""
        return int(self.max_disk_gib * BYTES_PER_GIB)

    @property
    def effective_run_date(self) -> str:
        """Return the pinned run_date or, if unset, the current date."""
        return self.run_date or _today()

    @property
    def db_path(self) -> Path:
        """Return the central SQLite metadata store path (shared across days)."""
        return self.runs_root / "runs.db"

    @property
    def data_dir(self) -> Path:
        """Return date-partitioned directory under the runs root."""
        resolved = (self.runs_root / self.effective_run_date).resolve()
        if resolved.parent != self.runs_root:
            raise ValueError("run_date escapes runs_root")
        return resolved

    def ensure_dirs(self) -> None:
        """Create the runs root and current date-partitioned directory if missing."""
        self.runs_root.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
