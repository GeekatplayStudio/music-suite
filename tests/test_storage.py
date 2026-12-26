from __future__ import annotations

from pathlib import Path

import pytest

from audioqi.storage import sanitize_filename


def test_sanitize_filename_strips_path_traversal() -> None:
    assert sanitize_filename("..\\..\\evil.mp3") == "evil.mp3"
    assert sanitize_filename("../../evil.mp3") == "evil.mp3"


def test_sanitize_filename_normalizes_special_chars() -> None:
    assert sanitize_filename("mix master (v1).wav") == "mix_master_v1_.wav"


def test_sanitize_filename_keeps_every_alphabet() -> None:
    """A song called "Начало" was listed as "_"."""
    assert sanitize_filename("Начало Игры.mp3") == "Начало_Игры.mp3"
    assert sanitize_filename("名前.wav") == "名前.wav"
    assert sanitize_filename("Cafe\u0301.wav") == "Café.wav"
    assert sanitize_filename("..\\..\\Песня<>:|?*.wav") == "Песня_.wav"
    long = sanitize_filename("Я" * 300 + ".flac")
    assert long.endswith(".flac") and len(long.encode()) < 255


def test_sanitize_filename_fallback_for_empty() -> None:
    assert sanitize_filename("") == "upload.bin"
    assert sanitize_filename("   ") == "upload.bin"


def test_a_status_file_is_never_seen_half_written(tmp_path: Path) -> None:
    """The page takes an unreadable status for "nothing running" and stops following the job."""
    import threading

    from audioqi.storage import read_json, write_json

    path = tmp_path / "status.json"
    write_json(path, {"n": 0, "pad": "x" * 20_000})
    stop = threading.Event()
    problems: list[BaseException] = []

    def read() -> None:
        while not stop.is_set():
            try:
                assert len(read_json(path)["pad"]) == 20_000
            except BaseException as exc:
                problems.append(exc)
                return

    reader = threading.Thread(target=read)
    reader.start()
    for n in range(150):
        write_json(path, {"n": n, "pad": "x" * 20_000})
    stop.set()
    reader.join(timeout=30)
    assert not problems
    assert [item.name for item in tmp_path.iterdir()] == ["status.json"]


def test_a_failed_write_keeps_the_old_file(tmp_path: Path) -> None:
    from audioqi.storage import read_json, write_json

    path = tmp_path / "status.json"
    write_json(path, {"ok": True})
    with pytest.raises(TypeError):
        write_json(path, {"bad": object()})
    assert read_json(path) == {"ok": True}
    assert [item.name for item in tmp_path.iterdir()] == ["status.json"]
