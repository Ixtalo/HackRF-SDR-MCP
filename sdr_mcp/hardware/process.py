"""Thin subprocess wrapper with uniform error mapping."""

import subprocess


class ToolTimeout(RuntimeError):
    """Raised when an external tool exceeds its timeout."""


def run_tool(cmd: list[str], timeout_s: float, name: str) -> subprocess.CompletedProcess[str]:
    """Run cmd without a shell; map missing binary and timeout to RuntimeError."""
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
            shell=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"{name} not found in PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise ToolTimeout(f"{name} timed out") from exc
