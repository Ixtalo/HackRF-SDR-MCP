"""Pure sweep CSV parsing and statistics."""

import math

from sdr_mcp.hardware.models import Peak, SweepRequest, SweepSummary

TOP_PEAK_COUNT = 15


def percentile(sorted_vals: list[float], pct: float) -> float:
    """Return the nearest-rank percentile of an ascending list (-120 dB if empty)."""
    if not sorted_vals:
        return -120.0
    idx = int(round((len(sorted_vals) - 1) * pct))
    return sorted_vals[max(0, min(idx, len(sorted_vals) - 1))]


def parse_sweep_csv(raw_csv: str) -> list[tuple[float, float]]:
    """Parse hackrf_sweep CSV rows into (freq_mhz, power_db) pairs."""
    samples: list[tuple[float, float]] = []
    for line in raw_csv.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            continue
        try:
            f_low_hz = float(parts[2])
            step_hz = float(parts[4])
            powers = [float(x) for x in parts[6:] if x]
        except ValueError:
            continue
        if not (math.isfinite(f_low_hz) and math.isfinite(step_hz) and f_low_hz >= 0.0 and step_hz > 0.0):
            continue
        for idx, power_db in enumerate(powers):
            if not math.isfinite(power_db):
                continue
            samples.append((round((f_low_hz + idx * step_hz) / 1e6, 6), power_db))
    return samples


def summarize_sweep(run_id: str, req: SweepRequest, samples: list[tuple[float, float]]) -> SweepSummary:
    """Compute noise floor (10th percentile), threshold, and strongest peaks."""
    by_freq: dict[float, list[float]] = {}
    all_powers: list[float] = []
    for freq_mhz, db in samples:
        by_freq.setdefault(freq_mhz, []).append(db)
        all_powers.append(db)

    all_powers.sort()
    noise_floor_db = round(percentile(all_powers, 0.10), 1)
    threshold_db = round(noise_floor_db + req.snr_threshold_db, 1)

    stats: list[Peak] = []
    for freq_mhz, vals in by_freq.items():
        active_hits = sum(1 for v in vals if v >= threshold_db)
        stats.append(
            Peak(
                freq_mhz=freq_mhz,
                max_db=round(max(vals), 1),
                avg_db=round(sum(vals) / len(vals), 1),
                duty_cycle=round(active_hits / len(vals), 2),
            )
        )

    return SweepSummary(
        run_id=run_id,
        start_mhz=req.start_mhz,
        stop_mhz=req.stop_mhz,
        sample_count=len(samples),
        noise_floor_db=noise_floor_db,
        threshold_db=threshold_db,
        active_bin_count=sum(1 for s in stats if s.max_db >= threshold_db),
        top_peaks=sorted(stats, key=lambda p: p.max_db, reverse=True)[:TOP_PEAK_COUNT],
    )
