"""The first page: what's new and what's next."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QVBoxLayout, QWidget

from ..context import AppContext
from ..database.models import Idea
from ..database.repository import IdeaFilter
from .widgets import Card, IdeaCard, Page, button, clear, heading, label, row, when


class DashboardPage(Page):
    open_idea = Signal(int)
    save_idea = Signal(int)
    dismiss_idea = Signal(int)
    go_to = Signal(str)

    def __init__(self, app: AppContext) -> None:
        super().__init__("Dashboard")
        self._app = app
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._columns.setSpacing(18)
        self._main, self._side = QVBoxLayout(), QVBoxLayout()
        for column, stretch in ((self._main, 3), (self._side, 2)):
            column.setSpacing(12)
            holder = QWidget()
            holder.setLayout(column)
            column.setContentsMargins(0, 0, 0, 0)
            self._columns.addWidget(holder, stretch)
        self.body.addLayout(self._columns)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        narrow = event.size().width() < 820
        self._columns.setDirection(
            QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)

    def refresh(self) -> None:
        clear(self._main)
        clear(self._side)
        repo = self._app.repo
        latest = repo.find_ideas(IdeaFilter(saved=False, dismissed=False), limit=5)
        total = repo.count_ideas(IdeaFilter(saved=False, dismissed=False))

        self._main.addLayout(row(label("Latest discoveries", "section"), 1,
                                 button("Find new ideas", lambda: self.go_to.emit("discover"), "primary")))
        if latest:
            for idea in latest:
                card = IdeaCard(idea)
                card.opened.connect(self.open_idea)
                card.saved.connect(self.save_idea)
                card.dismissed.connect(self.dismiss_idea)
                self._main.addWidget(card)
            if total > len(latest):
                self._main.addLayout(row(
                    button(f"See all {total} suggestions", lambda: self.go_to.emit("discover"), "link"), 1))
        else:
            empty = Card()
            empty.body.addWidget(label("No new suggestions waiting", "name"))
            empty.body.addWidget(label(
                "Choose the fields you care about and IdeaForge will look for problems worth solving.", "muted"))
            self._main.addWidget(empty)
        self._main.addStretch(1)

        self._side.addWidget(self._schedule_card())
        self._side.addWidget(self._ideas_card(
            "Shortlisted", repo.find_ideas(IdeaFilter(status="shortlisted"), limit=4),
            "Mark a saved idea as shortlisted to keep it here."))
        self._side.addWidget(self._ideas_card(
            f"Saved ideas ({repo.count_ideas()})", repo.find_ideas(IdeaFilter(order="updated"), limit=4),
            "Ideas you save appear here.", "vault"))
        self._side.addWidget(self._ideas_card(
            "Recently researched", repo.find_ideas(
                IdeaFilter(saved=None, dismissed=False, researched=True, order="researched"), limit=4),
            "Open an idea and choose Research to check whether it already exists."))
        self._side.addWidget(self._sectors_card())
        self._side.addStretch(1)

    def _schedule_card(self) -> Card:
        card = Card("Next discovery")
        upcoming = self._app.repo.next_scheduled()
        if upcoming:
            schedule, moment = upcoming
            card.body.addWidget(label(when(moment), "name"))
            card.body.addWidget(label(f"{schedule.name}. Last success: {when(schedule.last_success_at)}", "small"))
            if schedule.last_error:
                card.body.addWidget(label(schedule.last_error, "bad"))
        else:
            card.body.addWidget(label("Nothing is scheduled.", "muted"))
        card.body.addLayout(row(button("Manage schedules", lambda: self.go_to.emit("schedule"), "link"), 1))
        return card

    def _ideas_card(self, title: str, ideas: list[Idea], empty: str, link: str = "") -> Card:
        card = Card(title)
        for idea in ideas:
            line = row(button(_fit(idea.title), lambda i=idea.id: self.open_idea.emit(i), "title"), 1)
            if idea.score is not None:
                line.addWidget(label(str(idea.score), "score", wrap=False))
            card.body.addLayout(line)
        if not ideas:
            card.body.addWidget(label(empty, "muted"))
        elif link:
            card.body.addLayout(row(button("Open vault", lambda: self.go_to.emit(link), "link"), 1))
        return card

    def _sectors_card(self) -> Card:
        card = Card("Your sectors")
        counts = self._app.repo.category_counts()
        favorites = [c for c in self._app.repo.categories() if c.favorite]
        for category in favorites:
            n = counts.get(category.id, 0)
            card.body.addLayout(heading(
                label(category.name), label(f"{n} saved", "small", wrap=False)))
        if not favorites:
            card.body.addWidget(label("The fields you choose for discovery are remembered here.", "muted"))
        return card


def _fit(title: str, limit: int = 38) -> str:
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"
