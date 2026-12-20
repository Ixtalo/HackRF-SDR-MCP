"""Pure builders for hackrf_sweep / hackrf_transfer argv lists (RX only)."""

import math
from pathlib import Path

from sdr_mcp.core.settings import Settings
from sdr_mcp.hardware.models import CaptureRequest, SweepRequest


def build_sweep_cmd(req: SweepRequest, settings: Settings) -> list[str]:
    """Build the hackrf_sweep argv, clamping whole-MHz bounds to configured limits."""
    start_int = max(int(settings.min_freq_mhz), math.floor(req.start_mhz))
    stop_int = min(int(settings.max_freq_mhz), math.ceil(req.stop_mhz))
    if stop_int <= start_int:
        stop_int = min(int(settings.max_freq_mhz), start_int + 1)
    return [
        "hackrf_sweep",
        "-f",
        f"{start_int}:{stop_int}",
        "-w",
        str(round(req.bin_mhz * 1_000_000)),
        "-a",
        "0",
        "-l",
        "16",
        "-g",
        "16",
        "-1",
    ]


def build_capture_cmd(req: CaptureRequest, iq_path: Path) -> list[str]:
    """Build the hackrf_transfer RX argv writing to iq_path."""
    gain_val = "16" if req.gain_mode == "safe" else "24"
    num_samples = int(req.sample_rate_mhz * 1_000_000 * req.seconds)
    return [
        "hackrf_transfer",
        "-r",
        str(iq_path),
        "-f",
        str(int(req.center_mhz * 1_000_000)),
        "-s",
        str(int(req.sample_rate_mhz * 1_000_000)),
        "-n",
        str(num_samples),
        "-a",
        "0",
        "-l",
        gain_val,
        "-g",
        gain_val,
    ]
