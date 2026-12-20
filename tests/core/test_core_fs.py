"""Unit tests for filesystem helpers in sdr_mcp.core.fs."""

import json
from pathlib import Path

import pytest

from sdr_mcp.core.fs import atomic_write_json, get_dir_size_bytes


class TestGetDirSizeBytes:
    """Directory size counts regular files only."""

    def test_missing_path_is_zero(self, tmp_path: Path) -> None:
        assert get_dir_size_bytes(tmp_path / "missing") == 0

    def test_sums_nested_regular_files(self, tmp_path: Path) -> None:
        (tmp_path / "sub").mkdir()
        (tmp_path / "a.bin").write_bytes(b"x" * 10)
        (tmp_path / "sub" / "b.bin").write_bytes(b"y" * 20)
        assert get_dir_size_bytes(tmp_path) == 30

    def test_ignores_symlinks(self, tmp_path: Path) -> None:
        outside = tmp_path / "outside.bin"
        outside.write_bytes(b"b" * 4096)
        runs = tmp_path / "runs"
        runs.mkdir()
        (runs / "data.bin").write_bytes(b"a" * 128)
        (runs / "link.bin").symlink_to(outside)
        assert get_dir_size_bytes(runs) == 128


class TestAtomicWriteJson:
    """atomic_write_json writes indented JSON atomically via a temp file."""

    def test_writes_indented_json_with_trailing_newline(self, tmp_path: Path) -> None:
        target = tmp_path / "cfg.json"
        returned = atomic_write_json(target, {"b": 1, "a": [1, 2]})
        assert returned == target
        text = target.read_text(encoding="utf-8")
        assert text == json.dumps({"b": 1, "a": [1, 2]}, indent=2) + "\n"

    def test_creates_missing_parent_dirs(self, tmp_path: Path) -> None:
        target = tmp_path / "deep" / "er" / "cfg.json"
        atomic_write_json(target, {"ok": True})
        assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}

    def test_leaves_no_temp_file_behind(self, tmp_path: Path) -> None:
        atomic_write_json(tmp_path / "cfg.json", {"x": 1})
        assert sorted(p.name for p in tmp_path.iterdir()) == ["cfg.json"]

    def test_failure_cleans_temp_file_and_keeps_original(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "cfg.json"
        target.write_text("original", encoding="utf-8")

        def boom(src: str, dst: str) -> None:
            raise OSError("replace failed")

        monkeypatch.setattr("sdr_mcp.core.fs.os.replace", boom)
        with pytest.raises(OSError, match="replace failed"):
            atomic_write_json(target, {"x": 1})
        assert target.read_text(encoding="utf-8") == "original"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["cfg.json"]
