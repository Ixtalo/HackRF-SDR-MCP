"""Pydantic models and constants for HackRF requests and results."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

VALID_SAMPLE_RATES_MHZ = (2.0, 4.0, 8.0, 10.0, 20.0)
# hackrf_sweep -w accepts 2445 Hz to 5 MHz.
MIN_BIN_MHZ = 0.0025
MAX_BIN_MHZ = 5.0


class SweepRequest(BaseModel):
    """Validated parameters for a passive hackrf_sweep run."""

    start_mhz: float = Field(ge=1.0, le=6000.0)
    stop_mhz: float = Field(ge=1.0, le=6000.0)
    seconds: int = Field(default=3, ge=1, le=60)
    bin_mhz: float = Field(default=1.0, ge=MIN_BIN_MHZ, le=MAX_BIN_MHZ)
    snr_threshold_db: float = Field(default=10.0, ge=1.0, le=60.0)

    @model_validator(mode="after")
    def _validate_freq_order(self) -> "SweepRequest":
        if self.stop_mhz <= self.start_mhz:
            raise ValueError("stop_mhz must be greater than start_mhz")
        return self


class CaptureRequest(BaseModel):
    """Validated parameters for a passive RX-only IQ capture."""

    center_mhz: float = Field(ge=1.0, le=6000.0)
    sample_rate_mhz: float = Field(default=8.0)
    seconds: int = Field(default=2, ge=1, le=30)
    gain_mode: Literal["safe", "medium"] = "safe"

    @field_validator("sample_rate_mhz")
    @classmethod
    def _validate_sample_rate(cls, v: float) -> float:
        if v not in VALID_SAMPLE_RATES_MHZ:
            raise ValueError(f"sample_rate_mhz must be one of {VALID_SAMPLE_RATES_MHZ}")
        return v


class Peak(BaseModel):
    """Per-frequency statistics of one sweep bin."""

    freq_mhz: float
    max_db: float
    avg_db: float
    duty_cycle: float


class SweepSummary(BaseModel):
    """Result of a sweep: noise floor, threshold, and strongest peaks."""

    run_id: str
    start_mhz: float
    stop_mhz: float
    sample_count: int
    noise_floor_db: float
    threshold_db: float
    active_bin_count: int
    top_peaks: list[Peak]


class CaptureSummary(BaseModel):
    """Result of an IQ capture."""

    run_id: str
    ok: bool
    center_mhz: float
    sample_rate_mhz: float
    seconds: int
    file: str
    bytes: int
    stderr_tail: str
