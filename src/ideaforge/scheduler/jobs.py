"""Scheduled discovery.

The `schedules` table is the single source of truth. APScheduler provides the
calendar arithmetic and one light check every 30 seconds. That one check
handles on-time runs, runs missed while the app was closed and runs missed
while the laptop slept, so they can't disagree.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from tzlocal import get_localzone

from ..core.events import SCHEDULES_CHANGED, EventBus
from ..core.jobs import Cancelled, JobContext, JobRunner, UserFacingError
from ..core.schemas import DiscoveryMode
from ..database.models import Schedule, utcnow
from ..database.repository import Repository
from ..providers.base import ProviderUnavailable
from ..services.discovery_service import DiscoveryResult, DiscoveryService

log = logging.getLogger(__name__)
TICK_SECONDS = 30
LATE_AFTER = timedelta(minutes=10)
RETRY_AFTER = timedelta(minutes=30)
MAX_RETRIES = 3


def next_run(schedule: Schedule, after: datetime) -> datetime:
    """The first time strictly after `after`, in the computer's own time zone."""
    if schedule.frequency == "custom":
        return after + timedelta(hours=max(1, schedule.interval_hours))
    hour, minute = (int(part) for part in schedule.time_of_day.split(":"))
    days = ",".join(str(d) for d in sorted(schedule.weekdays)) if schedule.frequency == "weekly" else "*"
    trigger = CronTrigger(day_of_week=days or "0", hour=hour, minute=minute, timezone=get_localzone())
    found = trigger.get_next_fire_time(None, after + timedelta(seconds=1))
    assert found is not None  # a weekly or daily rule always has a next time
    return found


class DiscoveryScheduler:
    def __init__(self, repo: Repository, bus: EventBus, runner: JobRunner, discovery: DiscoveryService,
                 now: Callable[[], datetime] = utcnow) -> None:
        self._repo, self._bus, self._runner, self._discovery, self._now = repo, bus, runner, discovery, now
        self._timer: BackgroundScheduler | None = None

    # ---- life cycle ----

    def start(self) -> None:
        self.check_due()
        self._timer = BackgroundScheduler(timezone=get_localzone())
        self._timer.add_job(self.check_due, "interval", seconds=TICK_SECONDS, coalesce=True,
                            max_instances=1, misfire_grace_time=None)
        self._timer.start()

    def stop(self) -> None:
        if self._timer:
            self._timer.shutdown(wait=False)
            self._timer = None

    # ---- managing ----

    def add(self, **values: Any) -> Schedule:
        _validate(values)
        schedule = self._repo.add_schedule(**values)
        self._plan_next(schedule)
        self._bus.emit(SCHEDULES_CHANGED)
        return schedule

    def edit(self, schedule_id: int, **values: Any) -> None:
        _validate(values)
        self._repo.update_schedule(schedule_id, **values, retries=0, last_error="")
        schedule = self._repo.get_schedule(schedule_id)
        if schedule:
            self._plan_next(schedule)
        self._bus.emit(SCHEDULES_CHANGED)

    def set_enabled(self, schedule_id: int, enabled: bool) -> None:
        self._repo.update_schedule(schedule_id, enabled=enabled, retries=0)
        schedule = self._repo.get_schedule(schedule_id)
        if schedule:
            self._plan_next(schedule)
        self._bus.emit(SCHEDULES_CHANGED)

    def delete(self, schedule_id: int) -> None:
        self._runner.cancel(_key(schedule_id))
        self._repo.delete_schedule(schedule_id)
        self._bus.emit(SCHEDULES_CHANGED)

    def run_now(self, schedule_id: int) -> bool:
        schedule = self._repo.get_schedule(schedule_id)
        return bool(schedule) and self._submit(schedule)

    def _plan_next(self, schedule: Schedule) -> None:
        when = next_run(schedule, self._now()) if schedule.enabled else None
        self._repo.update_schedule(schedule.id, next_run_at=when)

    # ---- running ----

    def check_due(self) -> None:
        """Start every schedule whose time has come."""
        now = self._now()
        for schedule in self._repo.schedules():
            if not schedule.enabled:
                continue
            if schedule.next_run_at is None:
                self._plan_next(schedule)
                continue
            if schedule.next_run_at > now:
                continue
            missed = now - schedule.next_run_at > LATE_AFTER
            # Move the time on first, so neither a crash nor the next tick repeats this run.
            self._plan_next(schedule)
            if missed and not schedule.catch_up:
                log.info("Skipped missed run of schedule %s", schedule.id)
            else:
                self._submit(schedule)
            self._bus.emit(SCHEDULES_CHANGED)

    def _submit(self, schedule: Schedule) -> bool:
        return self._runner.submit(
            _key(schedule.id), schedule.name, lambda ctx: self._run(ctx, schedule.id))

    def _run(self, ctx: JobContext, schedule_id: int) -> DiscoveryResult | None:
        schedule = self._repo.get_schedule(schedule_id)
        if schedule is None:
            return None
        try:
            result = self._discovery.discover(
                ctx, DiscoveryMode(schedule.mode), schedule.category_ids, schedule.count, schedule_id)
        except Cancelled:
            raise
        except Exception as exc:
            changes: dict[str, Any] = {
                "last_error": str(exc) if isinstance(exc, UserFacingError) else type(exc).__name__}
            if isinstance(exc, ProviderUnavailable) and schedule.enabled and schedule.retries < MAX_RETRIES:
                retry_at = self._now() + RETRY_AFTER
                if schedule.next_run_at is None or retry_at < schedule.next_run_at:
                    changes |= {"next_run_at": retry_at, "retries": schedule.retries + 1}
            else:
                changes["retries"] = 0
            self._repo.update_schedule(schedule_id, **changes)
            self._bus.emit(SCHEDULES_CHANGED)
            raise
        self._repo.update_schedule(
            schedule_id, last_success_at=self._now(), last_error=result.warning, retries=0)
        self._bus.emit(SCHEDULES_CHANGED)
        return result


def _key(schedule_id: int) -> str:
    return f"schedule:{schedule_id}"


def _validate(values: dict[str, Any]) -> None:
    if not values.get("name", "x").strip():
        raise UserFacingError("Give the schedule a name.")
    if values.get("frequency") == "weekly" and not values.get("weekdays"):
        raise UserFacingError("Choose at least one day of the week.")
    if "category_ids" in values and not values["category_ids"]:
        raise UserFacingError("Choose at least one category.")
