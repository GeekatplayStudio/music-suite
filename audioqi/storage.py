from __future__ import annotations

import contextlib
import json
import os
import re
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from audioqi.config import get_settings

SETTINGS = get_settings()
_BUSY_TRIES = 10


def new_run_id() -> str:
    return str(uuid4())


def run_dir_for(run_id: str) -> Path:
    run_dir = SETTINGS.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "charts").mkdir(parents=True, exist_ok=True)
    return run_dir


def upload_path_for(run_id: str, filename: str) -> Path:
    upload_dir = SETTINGS.uploads_dir / run_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe = sanitize_filename(filename)
    return upload_dir / safe


def sanitize_filename(filename: str) -> str:
    # Prevent path traversal and normalize hostile filename input.
    # Backslashes are separators only on Windows, so split on both everywhere.
    base = Path(filename.replace("\\", "/")).name.strip()
    if not base:
        return "upload.bin"
    # Letters of every alphabet stay: the name is what the song is called in the app.
    cleaned = re.sub(r"[^\w.-]+", "_", unicodedata.normalize("NFC", base))
    # Disks count bytes, and most alphabets need two or three of them per letter.
    stem, dot, suffix = cleaned.rpartition(".")
    if dot and stem and len(suffix) <= 10:
        return f"{_clip_bytes(stem, 180)}.{suffix}"
    return _clip_bytes(cleaned, 190) or "upload.bin"


def _clip_bytes(name: str, limit: int) -> str:
    return name.encode("utf-8")[:limit].decode("utf-8", errors="ignore")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON in one step: a reader sees the old file or the new one, never half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, sort_keys=True)
        _while_busy(lambda: os.replace(tmp, path))
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def read_json(path: Path) -> dict[str, Any]:
    def read() -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    return _while_busy(read)


def _while_busy[T](action: Callable[[], T]) -> T:
    """Windows refuses a file that someone else is just reading or replacing; try again."""
    for _ in range(_BUSY_TRIES - 1):
        try:
            return action()
        except PermissionError:
            time.sleep(0.02)
    return action()
