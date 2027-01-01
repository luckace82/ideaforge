"""Dialogs for editing ideas and schedules."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QTimeEdit, QVBoxLayout, QWidget)

from ..context import AppContext
from ..core.jobs import UserFacingError
from ..core.schemas import MODE_LABELS, DiscoveryMode
from ..database.models import Idea, Schedule
from .widgets import CategoryPicker, button, guard_wheel, label, row

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def confirm(parent: QWidget, title: str, text: str, action: str) -> bool:
    box = QMessageBox(QMessageBox.Icon.NoIcon, title, text, parent=parent)
    yes = box.addButton(action, QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole))
    box.exec()
    return box.clickedButton() is yes


class FormDialog(QDialog):
    """A form with an inline error line. Subclasses implement submit()."""

    def __init__(self, parent: QWidget | None, title: str, action: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(680)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 18)
        outer.setSpacing(12)
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        outer.addLayout(self.form)
        self._wide = QVBoxLayout()
        outer.addLayout(self._wide)
        self.error = label("", "bad")
        self.error.hide()
        outer.addWidget(self.error)
        self.ok = button(action, self._try, "primary")
        self.ok.setDefault(True)
        cancel: QPushButton = button("Cancel", self.reject)
        cancel.setAutoDefault(False)
        outer.addLayout(row(1, cancel, self.ok))

    def add_wide(self, name: str, widget: QWidget) -> None:
        """Add something below the form that needs the full width."""
        self._wide.addWidget(label(name))
        self._wide.addWidget(widget)

    def _try(self) -> None:
        try:
            self.submit()
        except UserFacingError as exc:
            self.error.setText(str(exc))
            self.error.show()
        else:
            self.accept()

    def submit(self) -> None:
        raise NotImplementedError


class IdeaDialog(FormDialog):
    def __init__(self, parent: QWidget | None, app: AppContext, idea: Idea | None = None,
                 problem: str = "") -> None:
        super().__init__(parent, "Edit idea" if idea else "Add your own idea", "Save changes" if idea else "Add idea")
        self._app, self._idea = app, idea
        self.idea_id: int | None = idea.id if idea else None
        self.title = QLineEdit(idea.title if idea else "")
        self.title.setMaxLength(200)
        self.problem, self.solution, self.audience = (QPlainTextEdit() for _ in range(3))
        for editor, text, height in (
            (self.problem, idea.problem if idea else problem, 90), (self.solution, idea.solution if idea else "", 90),
            (self.audience, idea.audience if idea else "", 56)):
            editor.setPlainText(text)
            editor.setFixedHeight(height)
            editor.setTabChangesFocus(True)
        self.tags = QLineEdit(", ".join(t.name for t in idea.tags) if idea else "")
        self.tags.setPlaceholderText("Separate tags with commas")
        self.categories = CategoryPicker()
        self.categories.set_categories(app.repo.categories(), [c.id for c in idea.categories] if idea else [])
        for name, widget in (
            ("Title", self.title), ("Problem", self.problem), ("Solution", self.solution),
            ("Audience", self.audience), ("Tags", self.tags)):
            self.form.addRow(name, widget)
        self.add_wide("Categories", self.categories)

    def submit(self) -> None:
        fields: dict[str, Any] = dict(
            title=self.title.text(), problem=self.problem.toPlainText(), solution=self.solution.toPlainText(),
            audience=self.audience.toPlainText(), tags=self.tags.text().split(","),
            category_ids=self.categories.selected())
        if self._idea:
            self._app.ideas.edit(self._idea.id, **fields)
        else:
            self.idea_id = self._app.ideas.create(**fields).id


class ScheduleDialog(FormDialog):
    FREQUENCIES = [("Every day", "daily"), ("On chosen days", "weekly"), ("Every few hours", "custom")]

    def __init__(self, parent: QWidget | None, app: AppContext, schedule: Schedule | None = None) -> None:
        super().__init__(parent, "Edit schedule" if schedule else "New schedule",
                         "Save changes" if schedule else "Create schedule")
        self._app, self._schedule = app, schedule
        s = schedule
        self.name = QLineEdit(s.name if s else "Daily ideas")
        self.name.setMaxLength(80)
        self.frequency = QComboBox()
        for text, value in self.FREQUENCIES:
            self.frequency.addItem(text, value)
        self.time = QTimeEdit(QTime.fromString(s.time_of_day if s else "09:00", "HH:mm"))
        self.time.setDisplayFormat("HH:mm")
        self.days = [QCheckBox(day) for day in DAYS]
        for i, box in enumerate(self.days):
            box.setChecked(i in (s.weekdays if s and s.weekdays else [0]))
        self.day_row = QWidget()
        self.day_row.setLayout(row(*self.days, 1))
        self.hours = QSpinBox()
        self.hours.setRange(1, 720)
        self.hours.setSuffix(" hours")
        self.hours.setValue(s.interval_hours if s else 48)
        self.mode = QComboBox()
        for mode, text in MODE_LABELS.items():
            self.mode.addItem(text, str(mode))
        self.count = QSpinBox()
        self.count.setRange(1, 12)
        self.count.setValue(s.count if s else app.settings.ideas_per_run)
        self.catch_up = QCheckBox("If the computer was off, run when IdeaForge next opens")
        self.catch_up.setChecked(s.catch_up if s else True)
        self.categories = CategoryPicker()
        all_categories = app.repo.categories()
        self.categories.set_categories(
            all_categories, s.category_ids if s else [c.id for c in all_categories if c.favorite])
        for name, widget in (
            ("Name", self.name), ("Repeat", self.frequency), ("Days", self.day_row), ("Time", self.time),
            ("Interval", self.hours), ("Look for", self.mode), ("Ideas each time", self.count),
            ("", self.catch_up)):
            self.form.addRow(name, widget)
        self.add_wide("Categories", self.categories)
        if s:
            self.frequency.setCurrentIndex(self.frequency.findData(s.frequency))
            self.mode.setCurrentIndex(self.mode.findData(s.mode))
        self.frequency.currentIndexChanged.connect(self._show_relevant)
        self._show_relevant()
        guard_wheel(self)

    def _show_relevant(self) -> None:
        kind = self.frequency.currentData()
        self.form.setRowVisible(self.day_row, kind == "weekly")
        self.form.setRowVisible(self.time, kind != "custom")
        self.form.setRowVisible(self.hours, kind == "custom")

    def submit(self) -> None:
        values = dict(
            name=self.name.text().strip(), frequency=self.frequency.currentData(),
            time_of_day=self.time.time().toString("HH:mm"),
            weekdays=[i for i, box in enumerate(self.days) if box.isChecked()],
            interval_hours=self.hours.value(), mode=self.mode.currentData(), count=self.count.value(),
            category_ids=self.categories.selected(), catch_up=self.catch_up.isChecked())
        if self._schedule:
            self._app.scheduler.edit(self._schedule.id, **values)
        else:
            self._app.scheduler.add(**values)
