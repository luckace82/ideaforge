"""Check any description against the outside world, and revisit researched ideas."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLineEdit, QVBoxLayout

from ..context import AppContext
from ..core.jobs import JobInfo
from ..database.repository import IdeaFilter
from ..providers.search import SearchOutcome
from .idea_detail import add_source
from .widgets import Card, IdeaCard, Page, button, clear, heading, label, row

KIND_LABELS = {"product": "Products and websites", "repository": "Open-source projects",
               "paper": "Research papers", "discussion": "Discussions"}


class ResearchPage(Page):
    open_idea = Signal(int)
    add_idea = Signal(str)
    problem = Signal(str)

    def __init__(self, app: AppContext) -> None:
        super().__init__("Research")
        self._app = app
        self._outcome: SearchOutcome | None = None
        self._asked = ""
        card = Card("Does it already exist?")
        card.body.addWidget(label(
            "Describe an idea to search products, open-source projects, papers and discussions. "
            "The main words of your description are sent to public search services.", "muted"))
        self.query = QLineEdit()
        self.query.setPlaceholderText("For example: shared calendar for irrigation pumps")
        self.query.setMaxLength(300)
        self.query.returnPressed.connect(self._search)
        self.go = button("Search", self._search, "primary")
        line = row(self.query, self.go)
        line.setStretch(0, 1)
        card.body.addLayout(line)
        self.body.addWidget(card)
        self._results = QVBoxLayout()
        self._results.setSpacing(12)
        self.body.addLayout(self._results)
        self.body.addWidget(label("Recently researched ideas", "section"))
        self._recent = QVBoxLayout()
        self._recent.setSpacing(10)
        self.body.addLayout(self._recent)

    def _search(self) -> None:
        text = self.query.text().strip()
        if not text:
            self.problem.emit("Describe what you want to look for.")
            return
        if self._app.start_search(text):
            self._asked = text
        self.update_busy()

    def update_busy(self) -> None:
        busy = self._app.jobs.is_active("search")
        self.go.setEnabled(not busy)
        self.go.setText("Searching…" if busy else "Search")

    def job_finished(self, info: JobInfo) -> None:
        if info.key == "search" and info.state == "done":
            self._outcome = info.result
            self._show_results()

    def _show_results(self) -> None:
        clear(self._results)
        if self._outcome is None:
            return
        outcome = self._outcome
        self._results.addLayout(heading(
            label(f"{len(outcome.results)} results for “{self._asked}”", "section"),
            button("Save as an idea", lambda: self.add_idea.emit(self._asked))))
        if outcome.problems:
            self._results.addWidget(label("Not searched: " + "; ".join(outcome.problems), "small"))
        if not outcome.results:
            self._results.addWidget(label("Nothing was found. Try fewer or more common words.", "muted"))
        for kind, name in KIND_LABELS.items():
            rows = [r for r in outcome.results if r.kind == kind]
            if rows:
                card = Card(name)
                for result in rows:
                    add_source(card, result)
                self._results.addWidget(card)

    def refresh(self) -> None:
        self.update_busy()
        clear(self._recent)
        ideas = self._app.repo.find_ideas(
            IdeaFilter(saved=None, dismissed=False, researched=True, order="researched"), limit=15)
        for idea in ideas:
            card = IdeaCard(idea, compact=True)
            card.opened.connect(self.open_idea)
            self._recent.addWidget(card)
        if not ideas:
            self._recent.addWidget(label(
                "None yet. Open an idea and choose Research for a full comparison with what exists.", "muted"))
