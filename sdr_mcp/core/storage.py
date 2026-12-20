"""SQLite metadata store for RX-only sweep and IQ capture runs."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger

_COLUMNS = "run_id, run_type, created_at, start_mhz, stop_mhz, noise_floor_db, summary_json"


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "run_id": row["run_id"],
        "run_type": row["run_type"],
        "created_at": row["created_at"],
        "start_mhz": row["start_mhz"],
        "stop_mhz": row["stop_mhz"],
        "noise_floor_db": row["noise_floor_db"],
        "summary": json.loads(row["summary_json"]),
    }


class RunStore:
    """Persists compact measurement summaries for cross-turn comparison."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS runs (
                        run_id TEXT PRIMARY KEY,
                        run_type TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        start_mhz REAL,
                        stop_mhz REAL,
                        noise_floor_db REAL,
                        summary_json TEXT NOT NULL
                    )
                    """
                )

    def save_run(
        self,
        run_id: str,
        run_type: str,
        summary: dict[str, Any],
        start_mhz: float | None = None,
        stop_mhz: float | None = None,
        noise_floor_db: float | None = None,
    ) -> None:
        """Insert a run summary record."""
        created_at = datetime.now(UTC).isoformat()
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    f"INSERT INTO runs ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (run_id, run_type, created_at, start_mhz, stop_mhz, noise_floor_db, json.dumps(summary)),
                )

    def import_from(self, source: Path) -> int:
        """Copy runs from another runs.db, ignoring existing run_ids. Returns rows imported."""
        try:
            with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as src:
                rows = src.execute(f"SELECT {_COLUMNS} FROM runs").fetchall()
        except sqlite3.DatabaseError as exc:
            logger.warning("Skipping unreadable legacy run store {}: {}", source, exc)
            return 0
        with closing(self._connect()) as conn:
            with conn:
                before = conn.total_changes
                conn.executemany(
                    f"INSERT OR IGNORE INTO runs ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    rows,
                )
                return conn.total_changes - before

    def list_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        """List recent run summaries."""
        safe_limit = max(1, min(limit, 50))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM runs ORDER BY created_at DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        return [_row_to_dict(r) for r in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Fetch a single run by ID."""
        with closing(self._connect()) as conn:
            row = conn.execute(f"SELECT {_COLUMNS} FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return None if row is None else _row_to_dict(row)
