"""Search, filter and manage saved ideas."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QComboBox, QLineEdit, QVBoxLayout

from ..context import AppContext
from ..database.repository import IdeaFilter
from .widgets import STATUS_LABELS, IdeaCard, Page, button, clear, label, row, wrapping_row

PAGE_SIZE = 30
DISMISSED = "dismissed"


class VaultPage(Page):
    open_idea = Signal(int)
    save_idea = Signal(int)
    add_idea = Signal()

    def __init__(self, app: AppContext) -> None:
        super().__init__()
        self._app, self._limit = app, PAGE_SIZE
        self.body.addLayout(row(label("Idea Vault", "title"), 1,
                                button("Add your own idea", self.add_idea.emit, "primary")))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search titles, text, notes, tags and categories")
        self.search.setClearButtonEnabled(True)
        self.body.addWidget(self.search)

        self.status, self.category, self.tag, self.score, self.order = (QComboBox() for _ in range(5))
        self.status.addItem("Any status", None)
        for value, text in STATUS_LABELS.items():
            self.status.addItem(text, str(value))
        self.status.addItem("Dismissed suggestions", DISMISSED)
        for text, number in (("Any score", None), ("50 or more", 50), ("70 or more", 70)):
            self.score.addItem(text, number)
        for text, key in (("Newest first", "newest"), ("Recently changed", "updated"),
                          ("Highest score", "score"), ("Title A to Z", "title")):
            self.order.addItem(text, key)
        for box, name in ((self.status, "Status"), (self.category, "Category"), (self.tag, "Tag"),
                          (self.score, "Score"), (self.order, "Sort order")):
            box.setAccessibleName(name)
        boxes = (self.status, self.category, self.tag, self.score, self.order)
        for box in boxes:
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.body.addWidget(wrapping_row(*boxes))

        self._clear = button("Clear filters", self.clear_filters, "link")
        self._summary = label("", "small")
        self.body.addLayout(row(self._summary, 1, self._clear))
        self._list = QVBoxLayout()
        self._list.setSpacing(12)
        self.body.addLayout(self._list)

        self._reload_choices()
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(200)
        self._typing.timeout.connect(self._filters_changed)
        self.search.textChanged.connect(lambda _: self._typing.start())
        for box in (self.status, self.category, self.tag, self.score, self.order):
            box.currentIndexChanged.connect(self._filters_changed)

    def current_filter(self) -> IdeaFilter:
        status = self.status.currentData()
        common = dict(
            text=self.search.text(), category_id=self.category.currentData(), tag=self.tag.currentData(),
            min_score=self.score.currentData(), order=self.order.currentData())
        if status == DISMISSED:
            return IdeaFilter(saved=None, dismissed=True, **common)
        return IdeaFilter(status=status, **common)

    def clear_filters(self) -> None:
        for box in (self.status, self.category, self.tag, self.score):
            box.blockSignals(True)
            box.setCurrentIndex(0)
            box.blockSignals(False)
        self.search.clear()
        self._filters_changed()

    def _filters_changed(self, *_: object) -> None:
        self._limit = PAGE_SIZE
        self._show()

    def _reload_choices(self) -> None:
        for box, first, rows in (
            (self.category, "Any category", [(c.name, c.id) for c in self._app.repo.categories()]),
            (self.tag, "Any tag", [(f"#{t}", t) for t in self._app.repo.tags()])):
            current = box.currentData()
            box.blockSignals(True)
            box.clear()
            box.addItem(first, None)
            for text, value in rows:
                box.addItem(text, value)
            box.setCurrentIndex(max(0, box.findData(current)))
            box.blockSignals(False)
            box.updateGeometry()

    def refresh(self) -> None:
        self._reload_choices()
        self._show()

    def _show(self) -> None:
        chosen = self.current_filter()
        ideas, total = self._app.repo.find_ideas(chosen, self._limit), self._app.repo.count_ideas(chosen)
        filtered = bool(chosen.text.strip() or self.status.currentData() or chosen.category_id
                        or chosen.tag or chosen.min_score)
        self._clear.setVisible(filtered)
        self._summary.setText(f"{total} idea{'' if total == 1 else 's'}")
        clear(self._list)
        for idea in ideas:
            card = IdeaCard(idea)
            card.opened.connect(self.open_idea)
            card.saved.connect(self.save_idea)
            self._list.addWidget(card)
        if not ideas:
            self._list.addWidget(label(
                "No ideas match. Try fewer filters." if filtered else
                "Your vault is empty. Save a suggestion from Discover, or add an idea of your own.", "muted"))
        elif total > len(ideas):
            self._list.addLayout(row(button("Show more", self._more), 1))

    def _more(self) -> None:
        self._limit += PAGE_SIZE
        self._show()
