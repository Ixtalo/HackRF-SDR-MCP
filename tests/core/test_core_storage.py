"""Unit tests for the SQLite RunStore."""

import sqlite3
from pathlib import Path

import pytest

from sdr_mcp.core.storage import RunStore


class TestRunStore:
    """Verify persistence, ordering, limits, and legacy import."""

    def test_save_get_and_list_roundtrip(self, tmp_path: Path) -> None:
        store = RunStore(tmp_path / "sub" / "runs.db")
        store.save_run("sweep_a", "sweep", {"peak": 1}, start_mhz=88.0, stop_mhz=108.0, noise_floor_db=-90.0)
        store.save_run("iq_b", "iq_capture", {"bytes": 2})

        got = store.get_run("sweep_a")
        assert got is not None
        assert got["summary"] == {"peak": 1}
        assert got["start_mhz"] == 88.0
        assert got["noise_floor_db"] == -90.0
        assert store.get_run("missing") is None
        assert [r["run_id"] for r in store.list_runs(limit=10)] == ["iq_b", "sweep_a"]

    @pytest.mark.parametrize(("limit", "expected"), [(0, 1), (-5, 1), (2, 2), (500, 3)])
    def test_list_runs_clamps_limit(self, tmp_path: Path, limit: int, expected: int) -> None:
        store = RunStore(tmp_path / "runs.db")
        for i in range(3):
            store.save_run(f"sweep_{i}", "sweep", {})
        assert len(store.list_runs(limit=limit)) == expected

    def test_duplicate_run_id_raises(self, tmp_path: Path) -> None:
        store = RunStore(tmp_path / "runs.db")
        store.save_run("sweep_a", "sweep", {})
        with pytest.raises(sqlite3.IntegrityError):
            store.save_run("sweep_a", "sweep", {})

    def test_import_from_skips_existing_and_broken_sources(self, tmp_path: Path) -> None:
        legacy = RunStore(tmp_path / "old" / "runs.db")
        legacy.save_run("sweep_old", "sweep", {"v": 1})
        broken = tmp_path / "broken.db"
        broken.write_bytes(b"not a sqlite database")

        store = RunStore(tmp_path / "runs.db")
        assert store.import_from(legacy.db_path) == 1
        assert store.import_from(legacy.db_path) == 0
        assert store.import_from(broken) == 0
        assert store.get_run("sweep_old") is not None
