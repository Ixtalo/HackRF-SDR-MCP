"""Filesystem helpers: directory size accounting and atomic JSON writes."""

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def get_dir_size_bytes(path: Path) -> int:
    """Return total byte size of regular non-symlink files under path."""
    if not path.exists():
        return 0
    total = 0
    for p in path.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        try:
            total += p.stat().st_size
        except OSError:
            continue
    return total


def atomic_write_json(path: Path, data: Any) -> Path:
    """Write data as indented JSON to path via a temp file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return path
