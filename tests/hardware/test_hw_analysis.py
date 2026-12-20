"""Unit tests for sweep CSV parsing and summary statistics."""

import math

from sdr_mcp.hardware.analysis import parse_sweep_csv, percentile, summarize_sweep
from sdr_mcp.hardware.models import SweepRequest

SAMPLE_CSV = (
    "2026-12-18, 08:30:00, 2400000000, 2404000000, 1000000.0, 20, -78.0, -75.0, -45.0, -76.0\n"
    "2026-12-18, 08:30:00, 2404000000, 2408000000, 1000000.0, 20, -77.0, -74.0, -79.0, -78.0\n"
)


class TestParseSweepCsv:
    """Verify hackrf_sweep CSV parser edge cases."""

    def test_parse_sweep_csv_count_and_frequencies(self) -> None:
        samples = parse_sweep_csv(SAMPLE_CSV)
        assert len(samples) == 8
        assert samples[0] == (2400.0, -78.0)
        assert samples[2] == (2402.0, -45.0)
        assert samples[-1] == (2407.0, -78.0)

    def test_parse_empty_and_whitespace(self) -> None:
        assert parse_sweep_csv("") == []
        assert parse_sweep_csv("   \n\n\t \n") == []

    def test_parse_skips_short_malformed_and_non_numeric_lines(self) -> None:
        raw = (
            "date, time, hz_low, hz_high, bin, num, db1\n"
            "2026-12-18, 08:30:00, 100000000, 101000000, 500000.0, 10\n"
            "2026-12-18, 08:30:00, 100000000, 102000000, 1000000.0, 10, bad, -65.0\n"
            "2026-12-18, 08:30:00, 433000000, 435000000, 1000000.0, 10, -70.0, -68.5,\n"
        )
        samples = parse_sweep_csv(raw)
        assert samples == [(433.0, -70.0), (434.0, -68.5)]

    def test_parse_rejects_non_finite_and_invalid_step_or_freq(self) -> None:
        raw = (
            "2026-12-18, 08:30:00, 433000000, 435000000, 0.0, 10, -70.0, -68.0\n"
            "2026-12-18, 08:30:00, -1000000, 435000000, 1000000.0, 10, -70.0\n"
            "2026-12-18, 08:30:00, 433000000, 435000000, 1000000.0, 10, nan, inf, -inf, -62.5\n"
        )
        samples = parse_sweep_csv(raw)
        assert len(samples) == 1
        assert math.isfinite(samples[0][0]) and math.isfinite(samples[0][1])
        assert samples[0] == (436.0, -62.5)


class TestPercentile:
    def test_empty_returns_floor(self) -> None:
        assert percentile([], 0.5) == -120.0

    def test_nearest_rank(self) -> None:
        assert percentile([1.0, 2.0, 3.0, 4.0, 5.0], 0.10) == 1.0
        assert percentile([1.0, 2.0, 3.0, 4.0, 5.0], 1.0) == 5.0


class TestSummarizeSweep:
    def test_summary_values_and_peak_order(self) -> None:
        req = SweepRequest(start_mhz=2400.0, stop_mhz=2408.0, snr_threshold_db=10.0)
        summary = summarize_sweep("sweep_x", req, parse_sweep_csv(SAMPLE_CSV))
        assert summary.run_id == "sweep_x"
        assert summary.sample_count == 8
        assert summary.noise_floor_db == -78.0
        assert summary.threshold_db == -68.0
        assert summary.active_bin_count == 1
        assert summary.top_peaks[0].freq_mhz == 2402.0
        assert summary.top_peaks[0].max_db == -45.0
        assert summary.top_peaks[0].duty_cycle == 1.0

    def test_empty_samples_and_top_15_limit(self) -> None:
        req = SweepRequest(start_mhz=100.0, stop_mhz=200.0)
        empty = summarize_sweep("r", req, [])
        assert empty.noise_floor_db == -120.0
        assert empty.top_peaks == []
        many = summarize_sweep("r", req, [(100.0 + i, -50.0 + i) for i in range(40)])
        assert len(many.top_peaks) == 15
