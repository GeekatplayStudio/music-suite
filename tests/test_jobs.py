"""The worker pool, and what happens to jobs that a shutdown cut off."""

from __future__ import annotations

import logging
import tempfile
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import apps.api.main as api_main
from audioqi import jobs
from audioqi.config import get_settings
from audioqi.conversion import read_conversion_state, write_conversion_state
from audioqi.db import SessionLocal, init_db
from audioqi.mastering import read_mastering_state, write_mastering_state
from audioqi.models import AnalysisRun


def test_tests_never_use_the_real_data_folder() -> None:
    """Some tests clear the whole library, so this must hold before any of them runs."""
    temp = Path(tempfile.gettempdir()).resolve()
    for settings in (get_settings(), api_main.SETTINGS):
        assert settings.data_dir.is_relative_to(temp)
        assert settings.db_path.is_relative_to(temp)
        assert not settings.data_dir.is_relative_to(settings.project_root)


def _run(tmp_path: Path, status: str) -> tuple[str, Path]:
    run_id = str(uuid.uuid4())
    run_dir = tmp_path / run_id
    run_dir.mkdir()
    init_db()
    with SessionLocal() as db:
        db.add(
            AnalysisRun(
                id=run_id,
                filename="song.wav",
                status=status,
                progress=40.0,
                input_path=str(run_dir / "song.wav"),
                run_dir=str(run_dir),
            )
        )
        db.commit()
    return run_id, run_dir


@pytest.mark.parametrize("status", ["queued", "running"])
def test_jobs_cut_off_by_a_restart_can_be_started_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    submitted: list[str] = []
    monkeypatch.setattr(api_main, "submit", lambda run_id, _fn: submitted.append(run_id))
    run_id, run_dir = _run(tmp_path, status)
    write_conversion_state(run_dir, {"status": status, "requested_formats": ["mp3"]})
    write_mastering_state(run_dir, {"status": status, "preset": "club"})

    with TestClient(api_main.app) as client:  # Entering it starts the API.
        body = client.get(f"/runs/{run_id}").json()
        assert body["status"] == "failed"
        assert body["error_message"] == api_main.JOB_INTERRUPTED
        assert read_conversion_state(run_dir)["status"] == "failed"
        assert read_conversion_state(run_dir)["requested_formats"] == ["mp3"]
        mastering = read_mastering_state(run_dir)
        assert (mastering["status"], mastering["preset"]) == ("failed", "club")
        assert mastering["detail"] == api_main.JOB_INTERRUPTED

        assert client.post(f"/runs/{run_id}/analyze").json()["status"] == "queued"
        assert client.post(f"/runs/{run_id}/convert?formats=mp3").status_code == 200
        assert client.post(f"/runs/{run_id}/master").status_code == 200
    assert submitted == [run_id, f"{run_id}:convert", f"{run_id}:master"]


def test_finished_songs_are_left_alone_by_a_restart(tmp_path: Path) -> None:
    run_id, run_dir = _run(tmp_path, "completed")
    write_mastering_state(run_dir, {"status": "completed", "progress": 100.0})
    before = (run_dir / "mastering_status.json").read_bytes()
    with TestClient(api_main.app) as client:
        body = client.get(f"/runs/{run_id}").json()
    assert (body["status"], body["error_message"]) == ("completed", None)
    assert (run_dir / "mastering_status.json").read_bytes() == before


def test_a_crashed_job_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    def crash() -> None:
        raise RuntimeError("disk full")

    with caplog.at_level(logging.ERROR, logger="audioqi.jobs"):
        future = jobs.submit("crash", crash)
        assert isinstance(future.exception(timeout=10), RuntimeError)
        # The log line follows the result by a moment, from the worker's thread.
        deadline = time.monotonic() + 10
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)
    assert any("crash" in r.getMessage() and r.exc_info for r in caplog.records)


def test_finished_jobs_are_forgotten_but_unfinished_ones_never(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from concurrent.futures import Future

    monkeypatch.setattr(jobs, "_KEEP_FINISHED", 3)
    waiting: Future[None] = Future()
    futures: dict[str, Future[None]] = {"waiting": waiting}
    for index in range(10):
        futures[f"done-{index}"] = Future()
        futures[f"done-{index}"].set_result(None)
    monkeypatch.setattr(jobs, "_FUTURES", futures)
    jobs.submit("new", lambda: None).result(timeout=10)
    assert jobs.get_future("waiting") is waiting
    assert [key for key in futures if key.startswith("done")] == ["done-7", "done-8", "done-9"]
    assert jobs.get_future("new") is not None


def test_open_plugin_windows_leave_the_workers_free() -> None:
    from threading import Event

    closed = Event()
    windows = [jobs.submit_window(f"window-{n}", lambda: closed.wait(30) and None) for n in range(4)]
    try:
        jobs.submit("analysis", lambda: None).result(timeout=10)
        assert all(jobs.get_future(f"window-{n}") is not None for n in range(4))
    finally:
        closed.set()
    for window in windows:
        window.result(timeout=10)


def test_a_queue_reset_does_not_disown_running_jobs() -> None:
    from threading import Event

    started, finish = Event(), Event()

    def work() -> None:
        started.set()
        finish.wait(30)

    future = jobs.submit("still-running", work)
    assert started.wait(10)
    try:
        jobs.reset_executor()
        assert jobs.get_future("still-running") is future
    finally:
        finish.set()
    future.result(timeout=10)
