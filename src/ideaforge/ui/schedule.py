"""Scheduled discovery."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QVBoxLayout

from ..context import AppContext
from ..core.schemas import MODE_LABELS, DiscoveryMode
from ..database.models import Schedule
from .dialogs import DAYS, ScheduleDialog, confirm
from .widgets import Card, Page, button, clear, heading, label, row, when


def describe(schedule: Schedule) -> str:
    if schedule.frequency == "custom":
        hours = schedule.interval_hours
        return "Every hour" if hours == 1 else f"Every {hours} hours"
    if schedule.frequency == "weekly":
        return f"{', '.join(DAYS[d] for d in sorted(schedule.weekdays))} at {schedule.time_of_day}"
    return f"Every day at {schedule.time_of_day}"


class SchedulePage(Page):
    problem = Signal(str)

    def __init__(self, app: AppContext) -> None:
        super().__init__()
        self._app = app
        self.body.addLayout(row(label("Schedule", "title"), 1, button("New schedule", self._new, "primary")))
        self.body.addWidget(label(
            "Schedules run while IdeaForge is open. If the computer was off or asleep, a missed run can "
            "start the next time the app is open.", "muted"))
        self._list = QVBoxLayout()
        self._list.setSpacing(12)
        self.body.addLayout(self._list)

    def _new(self) -> None:
        ScheduleDialog(self, self._app).exec()

    def refresh(self) -> None:
        clear(self._list)
        names = {c.id: c.name for c in self._app.repo.categories()}
        schedules = self._app.repo.schedules()
        for schedule in schedules:
            self._list.addWidget(self._card(schedule, names))
        if not schedules:
            self._list.addWidget(label("Nothing is scheduled yet.", "muted"))

    def _card(self, schedule: Schedule, names: dict[int, str]) -> Card:
        card = Card()
        enabled = QCheckBox("On")
        enabled.setAccessibleName(f"{schedule.name} is on")
        enabled.setChecked(schedule.enabled)
        enabled.toggled.connect(lambda on, i=schedule.id: self._app.scheduler.set_enabled(i, on))
        card.body.addLayout(heading(label(schedule.name, "section"), enabled))
        fields = ", ".join(names[i] for i in schedule.category_ids if i in names) or "No categories"
        plural = "idea" if schedule.count == 1 else "ideas"
        card.body.addWidget(label(
            f"{describe(schedule)}. {schedule.count} {plural}, {MODE_LABELS[DiscoveryMode(schedule.mode)].lower()}."))
        card.body.addWidget(label(fields, "muted"))
        following = when(schedule.next_run_at) if schedule.next_run_at else "Off"
        card.body.addWidget(label(
            f"Next run: {following}  ·  Last success: {when(schedule.last_success_at)}", "small"))
        if schedule.last_error:
            retry = "  It will try again at the next run." if schedule.enabled else ""
            card.body.addWidget(label(f"Last problem: {schedule.last_error}{retry}", "bad"))
        running = self._app.jobs.is_active(f"schedule:{schedule.id}")
        now = button("Running…" if running else "Run now", lambda: self._run(schedule.id))
        now.setEnabled(not running)
        card.body.addLayout(row(
            now, button("Edit", lambda: self._edit(schedule.id)), 1,
            button("Delete", lambda: self._delete(schedule), "danger")))
        return card

    def _run(self, schedule_id: int) -> None:
        if not self._app.scheduler.run_now(schedule_id):
            self.problem.emit("This schedule is already running.")
        self.refresh()

    def _edit(self, schedule_id: int) -> None:
        schedule = self._app.repo.get_schedule(schedule_id)
        if schedule:
            ScheduleDialog(self, self._app, schedule).exec()

    def _delete(self, schedule: Schedule) -> None:
        if confirm(self, "Delete schedule", f"Delete “{schedule.name}”? Ideas it found are kept.", "Delete"):
            self._app.scheduler.delete(schedule.id)
