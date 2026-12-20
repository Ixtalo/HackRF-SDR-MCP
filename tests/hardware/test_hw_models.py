"""Unit tests for hardware request/result models."""

import pytest
from pydantic import ValidationError

from sdr_mcp.hardware.models import CaptureRequest, CaptureSummary, Peak, SweepRequest, SweepSummary


class TestRequests:
    def test_sweep_requires_ascending_range(self) -> None:
        with pytest.raises(ValidationError):
            SweepRequest(start_mhz=440.0, stop_mhz=440.0)

    @pytest.mark.parametrize("bin_mhz", [0.002, 5.1])
    def test_sweep_bin_bounds(self, bin_mhz: float) -> None:
        with pytest.raises(ValidationError):
            SweepRequest(start_mhz=430.0, stop_mhz=440.0, bin_mhz=bin_mhz)

    def test_capture_rejects_invalid_sample_rate(self) -> None:
        with pytest.raises(ValidationError):
            CaptureRequest(center_mhz=433.92, sample_rate_mhz=5.0)

    def test_capture_defaults(self) -> None:
        req = CaptureRequest(center_mhz=433.92)
        assert (req.sample_rate_mhz, req.seconds, req.gain_mode) == (8.0, 2, "safe")


class TestSummaries:
    def test_sweep_summary_dump_is_plain_dict_with_stable_keys(self) -> None:
        dumped = SweepSummary(
            run_id="r",
            start_mhz=1.0,
            stop_mhz=2.0,
            sample_count=1,
            noise_floor_db=-90.0,
            threshold_db=-80.0,
            active_bin_count=0,
            top_peaks=[Peak(freq_mhz=1.0, max_db=-70.0, avg_db=-71.0, duty_cycle=0.5)],
        ).model_dump()
        assert list(dumped) == [
            "run_id", "start_mhz", "stop_mhz", "sample_count",
            "noise_floor_db", "threshold_db", "active_bin_count", "top_peaks",
        ]  # fmt: skip
        assert dumped["top_peaks"][0] == {
            "freq_mhz": 1.0,
            "max_db": -70.0,
            "avg_db": -71.0,
            "duty_cycle": 0.5,
        }

    def test_capture_summary_keys(self) -> None:
        dumped = CaptureSummary(
            run_id="iq_1", ok=True, center_mhz=1.0, sample_rate_mhz=8.0, seconds=1,
            file="/x", bytes=0, stderr_tail="",
        ).model_dump()  # fmt: skip
        assert list(dumped) == [
            "run_id",
            "ok",
            "center_mhz",
            "sample_rate_mhz",
            "seconds",
            "file",
            "bytes",
            "stderr_tail",
        ]
