"""A tiny thread-safe publish/subscribe bus. It knows nothing about Qt."""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

IDEAS_CHANGED = "ideas_changed"
CATEGORIES_CHANGED = "categories_changed"
SCHEDULES_CHANGED = "schedules_changed"
SETTINGS_CHANGED = "settings_changed"
JOB_UPDATED = "job_updated"

ALL_EVENTS = (IDEAS_CHANGED, CATEGORIES_CHANGED, SCHEDULES_CHANGED, SETTINGS_CHANGED, JOB_UPDATED)


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._handlers: dict[str, list[Callable[[Any], None]]] = defaultdict(list)

    def subscribe(self, event: str, handler: Callable[[Any], None]) -> Callable[[], None]:
        with self._lock:
            self._handlers[event].append(handler)

        def unsubscribe() -> None:
            with self._lock:
                if handler in self._handlers[event]:
                    self._handlers[event].remove(handler)

        return unsubscribe

    def emit(self, event: str, payload: Any = None) -> None:
        with self._lock:
            handlers = list(self._handlers[event])
        for handler in handlers:
            try:
                handler(payload)
            except Exception:  # one bad listener must not break the others
                log.exception("Event handler failed for %s", event)
