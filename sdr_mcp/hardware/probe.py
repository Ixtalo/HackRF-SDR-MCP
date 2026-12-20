"""hackrf_info probe used by status and doctor checks."""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class HackRFInfoProbe:
    """Outcome of a single hackrf_info invocation."""

    status: Literal["ok", "error", "missing", "timeout"]
    output: str


def probe_hackrf_info(
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    timeout_s: int = 10,
) -> HackRFInfoProbe:
    """Run hackrf_info and classify the result without raising."""
    runner = run_fn or subprocess.run
    try:
        proc = runner(
            ["hackrf_info"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
            shell=False,
        )
    except FileNotFoundError:
        return HackRFInfoProbe("missing", "hackrf_info not found in PATH")
    except subprocess.TimeoutExpired:
        return HackRFInfoProbe("timeout", "hackrf_info timed out")
    if proc.returncode == 0:
        return HackRFInfoProbe("ok", (proc.stdout or "").strip())
    return HackRFInfoProbe("error", (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip())
