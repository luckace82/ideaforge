"""Runs slow work one job at a time on a background thread.

Manual and scheduled work share this queue, so the GPU never gets two requests
at once, and a job whose key is already queued or running is refused.
"""
from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from .events import JOB_UPDATED, EventBus

log = logging.getLogger(__name__)
JobState = Literal["queued", "running", "done", "failed", "cancelled"]
ACTIVE = ("queued", "running")


class Cancelled(Exception):
    """Raised inside a job when the user stops it."""


class UserFacingError(Exception):
    """An error whose message is written for the user and says what to do next."""


@dataclass(frozen=True)
class JobInfo:
    key: str
    title: str
    state: JobState = "queued"
    message: str = ""
    result: Any = field(default=None, compare=False)


class JobContext:
    """Handed to the job so it can report progress and notice cancellation."""

    def __init__(self, report: Callable[[str], None] | None = None) -> None:
        self._cancel = threading.Event()
        self._report = report

    def progress(self, message: str) -> None:
        self.check()
        if self._report:
            self._report(message)

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled

    def cancel(self) -> None:
        self._cancel.set()


class JobRunner:
    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._lock = threading.Lock()
        self._jobs: dict[str, tuple[JobInfo, JobContext]] = {}
        self._queue: queue.Queue[tuple[str, Callable[[JobContext], Any]] | None] = queue.Queue()
        self._thread = threading.Thread(target=self._loop, name="ideaforge-jobs", daemon=True)
        self._thread.start()

    def submit(self, key: str, title: str, work: Callable[[JobContext], Any]) -> bool:
        """Queue a job. Returns False if the same job is already waiting or running."""
        info = JobInfo(key, title, message="Waiting to start")
        with self._lock:
            if key in self._jobs:
                return False
            self._jobs[key] = (info, JobContext(lambda text: self._update(key, message=text)))
        self._bus.emit(JOB_UPDATED, info)
        self._queue.put((key, work))
        return True

    def active(self) -> list[JobInfo]:
        with self._lock:
            return [info for info, _ in self._jobs.values()]

    def is_active(self, key: str) -> bool:
        with self._lock:
            return key in self._jobs

    def cancel(self, key: str) -> None:
        with self._lock:
            entry = self._jobs.get(key)
        if entry:
            entry[1].cancel()
            self._update(key, message="Stopping…")

    def shutdown(self, timeout: float = 2.0) -> None:
        with self._lock:
            contexts = [ctx for _, ctx in self._jobs.values()]
        for ctx in contexts:
            ctx.cancel()
        self._queue.put(None)
        self._thread.join(timeout)

    def _update(self, key: str, **changes: Any) -> None:
        with self._lock:
            entry = self._jobs.get(key)
            if entry is None:
                return
            info = replace(entry[0], **changes)
            if info.state in ACTIVE:
                self._jobs[key] = (info, entry[1])
            else:
                del self._jobs[key]
        self._bus.emit(JOB_UPDATED, info)

    def _loop(self) -> None:
        while (item := self._queue.get()) is not None:
            key, work = item
            with self._lock:
                ctx = self._jobs[key][1]
            try:
                ctx.check()
                self._update(key, state="running", message="Starting…")
                result = work(ctx)
                self._update(key, state="done", message="Done", result=result)
            except Cancelled:
                self._update(key, state="cancelled", message="Stopped")
            except UserFacingError as exc:
                self._update(key, state="failed", message=str(exc))
            except Exception as exc:
                log.exception("Job %s failed", key)
                self._update(
                    key, state="failed", message=f"Something went wrong ({type(exc).__name__}: {exc})"
                )
