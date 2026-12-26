from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock

from audioqi.config import get_settings

_SETTINGS = get_settings()
_EXECUTOR = ThreadPoolExecutor(max_workers=_SETTINGS.max_workers, thread_name_prefix="audioqi-job")
# Plugin windows stay open for as long as their user likes. On the pool above, two of them
# would leave no worker for anything else.
_WINDOWS = ThreadPoolExecutor(max_workers=16, thread_name_prefix="audioqi-window")
_FUTURES: dict[str, Future[None]] = {}
_LOCK = Lock()
_LOG = logging.getLogger(__name__)
# Finished jobs stay known for a while (their status may still be read), but not for ever.
_KEEP_FINISHED = 200


def _log_crash(run_id: str, future: Future[None]) -> None:
    """Jobs record their own failures; anything that still escapes must not vanish."""
    if not future.cancelled() and (error := future.exception()) is not None:
        _LOG.error("Background job %s crashed.", run_id, exc_info=error)


def _forget_old_jobs() -> None:
    """Drop the oldest finished jobs. The caller holds the lock."""
    finished = [run_id for run_id, future in _FUTURES.items() if future.done()]
    for run_id in finished[: max(0, len(finished) - _KEEP_FINISHED)]:
        del _FUTURES[run_id]


def submit(run_id: str, fn: Callable[[], None]) -> Future[None]:
    return _submit(run_id, fn, window=False)


def submit_window(run_id: str, fn: Callable[[], None]) -> Future[None]:
    """Run a job that waits for its user, without taking a worker from the real work."""
    return _submit(run_id, fn, window=True)


def _submit(run_id: str, fn: Callable[[], None], *, window: bool) -> Future[None]:
    with _LOCK:
        _forget_old_jobs()
        future = (_WINDOWS if window else _EXECUTOR).submit(fn)
        _FUTURES.pop(run_id, None)  # A job that runs again counts as new.
        _FUTURES[run_id] = future
    future.add_done_callback(lambda done: _log_crash(run_id, done))
    return future


def get_future(run_id: str) -> Future[None] | None:
    with _LOCK:
        return _FUTURES.get(run_id)


def reset_executor() -> dict[str, int]:
    """Cancel queued work and swap in a fresh executor.

    Running jobs may continue briefly (cannot be forcibly interrupted by futures API),
    but all queued futures are cancelled and new submissions use the new executor.
    """
    global _EXECUTOR, _FUTURES

    with _LOCK:
        old_executor = _EXECUTOR
        pending = 0
        running = 0
        done = 0
        cancelled = 0
        for future in _FUTURES.values():
            if future.done():
                done += 1
                continue
            pending += 1
            if future.cancel():
                cancelled += 1
            else:
                running += 1

        _EXECUTOR = ThreadPoolExecutor(
            max_workers=_SETTINGS.max_workers,
            thread_name_prefix="audioqi-job",
        )
        # What is still running keeps its entry: its owner asks whether a worker has it.
        _FUTURES = {run_id: future for run_id, future in _FUTURES.items() if not future.done()}

    old_executor.shutdown(wait=False, cancel_futures=True)
    return {
        "pending": pending,
        "running": running,
        "done": done,
        "cancelled": cancelled,
    }
