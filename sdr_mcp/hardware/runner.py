"""RX-only HackRF orchestration: device lock, quota, persistence."""

import json
import re
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from loguru import logger

from sdr_mcp.core.fs import get_dir_size_bytes
from sdr_mcp.core.settings import Settings
from sdr_mcp.core.storage import RunStore
from sdr_mcp.hardware.analysis import parse_sweep_csv, summarize_sweep
from sdr_mcp.hardware.commands import build_capture_cmd, build_sweep_cmd
from sdr_mcp.hardware.models import CaptureRequest, CaptureSummary, SweepRequest
from sdr_mcp.hardware.probe import probe_hackrf_info
from sdr_mcp.hardware.process import ToolTimeout, run_tool

RUN_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")
LEGACY_DB_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]/runs.db"


class HackRFRunner:
    """Executes strictly receive-only HackRF commands."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.settings.ensure_dirs()
        self.store = RunStore(self.settings.db_path)
        self._device_lock = threading.Lock()
        self._import_legacy_stores()

    def _import_legacy_stores(self) -> None:
        """Merge pre-0.2 per-day runs.db files into the central store (idempotent)."""
        for legacy in sorted(self.settings.runs_root.glob(LEGACY_DB_GLOB)):
            imported = self.store.import_from(legacy)
            if imported:
                logger.info("Imported {} runs from legacy store {}", imported, legacy)

    @contextmanager
    def _device(self) -> Iterator[None]:
        """Hold exclusive HackRF access; fail fast instead of colliding on USB."""
        if not self._device_lock.acquire(blocking=False):
            raise RuntimeError("HackRF device busy: another sweep or capture is running")
        try:
            yield
        finally:
            self._device_lock.release()

    def _safe_run_dir(self, run_id: str) -> Path:
        if not RUN_ID_RE.match(run_id):
            raise ValueError(f"Invalid run_id: {run_id!r}")
        path = (self.settings.data_dir / run_id).resolve()
        if self.settings.data_dir not in path.parents:
            raise ValueError("Path escapes configured run directory")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _check_quota(self, additional_bytes: int = 0) -> None:
        used = get_dir_size_bytes(self.settings.runs_root)
        if used + additional_bytes > self.settings.max_disk_bytes or (
            additional_bytes == 0 and used >= self.settings.max_disk_bytes
        ):
            limit_gib = self.settings.max_disk_bytes / (1024**3)
            raise RuntimeError(f"Storage quota exceeded ({limit_gib:.2f} GiB limit)")

    def get_status(self) -> dict[str, Any]:
        """Return HackRF device detection info, disk usage, and recent runs."""
        try:
            with self._device():
                probe = probe_hackrf_info()
            ok = probe.status == "ok"
            info = probe.output
        except RuntimeError as exc:
            ok = False
            info = str(exc)

        used_bytes = get_dir_size_bytes(self.settings.runs_root)
        return {
            "ok": ok,
            "rx_only": True,
            "run_dir": str(self.settings.data_dir),
            "info": info,
            "disk_used_mib": round(used_bytes / (1024 * 1024), 2),
            "disk_quota_gib": round(self.settings.max_disk_bytes / (1024**3), 2),
            "recent_runs": [r["run_id"] for r in self.store.list_runs(limit=10)],
        }

    def run_sweep(
        self,
        start_mhz: float,
        stop_mhz: float,
        seconds: int = 3,
        bin_mhz: float = 1.0,
        snr_threshold_db: float | None = None,
    ) -> dict[str, Any]:
        """Run a passive hackrf_sweep and return noise floor, threshold, and top peaks."""
        req = SweepRequest(
            start_mhz=start_mhz,
            stop_mhz=stop_mhz,
            seconds=seconds,
            bin_mhz=bin_mhz,
            snr_threshold_db=(
                self.settings.default_snr_threshold_db if snr_threshold_db is None else snr_threshold_db
            ),
        )
        if req.seconds > self.settings.max_sweep_seconds:
            raise ValueError(f"seconds exceeds max_sweep_seconds ({self.settings.max_sweep_seconds})")
        if req.start_mhz < self.settings.min_freq_mhz or req.stop_mhz > self.settings.max_freq_mhz:
            raise ValueError("Frequency range outside configured bounds")

        with self._device():
            self._check_quota()
            run_id, out_dir, samples = self._execute_sweep(req)
        summary = summarize_sweep(run_id, req, samples).model_dump()
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        self.store.save_run(
            run_id=run_id,
            run_type="sweep",
            summary=summary,
            start_mhz=req.start_mhz,
            stop_mhz=req.stop_mhz,
            noise_floor_db=summary["noise_floor_db"],
        )
        return summary

    def _execute_sweep(self, req: SweepRequest) -> tuple[str, Path, list[tuple[float, float]]]:
        """Run hackrf_sweep repeatedly until req.seconds elapse; caller holds the device lock."""
        run_id = f"sweep_{uuid.uuid4().hex[:8]}"
        out_dir = self._safe_run_dir(run_id)
        cmd = build_sweep_cmd(req, self.settings)

        samples: list[tuple[float, float]] = []
        deadline = time.monotonic() + req.seconds
        with (out_dir / "sweep.csv").open("w", encoding="utf-8") as fh:
            while time.monotonic() < deadline:
                try:
                    proc = run_tool(cmd, self.settings.subprocess_timeout_s, "hackrf_sweep")
                except ToolTimeout:
                    if not samples:
                        raise
                    break
                if proc.returncode != 0:
                    logger.warning("hackrf_sweep failed: {}", proc.stderr.strip())
                    if not samples:
                        raise RuntimeError(proc.stderr.strip() or "hackrf_sweep failed")
                    break
                fh.write(proc.stdout)
                samples.extend(parse_sweep_csv(proc.stdout))
        return run_id, out_dir, samples

    def capture_iq(
        self,
        center_mhz: float,
        sample_rate_mhz: float = 8.0,
        seconds: int = 2,
        gain_mode: Literal["safe", "medium"] = "safe",
    ) -> dict[str, Any]:
        """Record passive RX IQ samples (.cs8) under runs_root with a disk quota guard."""
        req = CaptureRequest(
            center_mhz=center_mhz,
            sample_rate_mhz=sample_rate_mhz,
            seconds=seconds,
            gain_mode=gain_mode,
        )
        if req.seconds > self.settings.max_capture_seconds:
            raise ValueError(f"seconds exceeds max_capture_seconds ({self.settings.max_capture_seconds})")
        if req.center_mhz < self.settings.min_freq_mhz or req.center_mhz > self.settings.max_freq_mhz:
            raise ValueError("Frequency outside configured bounds")

        with self._device():
            return self._execute_capture(req)

    def _execute_capture(self, req: CaptureRequest) -> dict[str, Any]:
        """Run hackrf_transfer in RX mode; caller holds the device lock."""
        self._check_quota(int(req.sample_rate_mhz * 1_000_000 * req.seconds * 2))

        run_id = f"iq_{uuid.uuid4().hex[:8]}"
        out_dir = self._safe_run_dir(run_id)
        iq_path = out_dir / "capture.cs8"

        proc = run_tool(
            build_capture_cmd(req, iq_path),
            max(self.settings.subprocess_timeout_s, req.seconds + 15),
            "hackrf_transfer",
        )
        summary = CaptureSummary(
            run_id=run_id,
            ok=proc.returncode == 0,
            center_mhz=req.center_mhz,
            sample_rate_mhz=req.sample_rate_mhz,
            seconds=req.seconds,
            file=str(iq_path),
            bytes=iq_path.stat().st_size if iq_path.exists() else 0,
            stderr_tail=proc.stderr.strip()[-300:],
        ).model_dump()
        (out_dir / "meta.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        self.store.save_run(
            run_id=run_id,
            run_type="iq_capture",
            summary=summary,
            start_mhz=max(0.0, req.center_mhz - req.sample_rate_mhz / 2),
            stop_mhz=min(self.settings.max_freq_mhz, req.center_mhz + req.sample_rate_mhz / 2),
        )
        return summary

    def list_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        """Return recent stored run summaries."""
        return self.store.list_runs(limit=limit)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Return a specific stored run summary by ID."""
        if not RUN_ID_RE.match(run_id):
            raise ValueError(f"Invalid run_id: {run_id!r}")
        return self.store.get_run(run_id)
