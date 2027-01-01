"""Choose what to look for and go through the suggestions."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QLineEdit, QSpinBox, QVBoxLayout

from ..context import AppContext
from ..core.jobs import UserFacingError
from ..core.schemas import MODE_LABELS, DiscoveryMode
from ..database.repository import IdeaFilter
from .widgets import Card, CategoryPicker, IdeaCard, Page, button, clear, label, row, wrapping_row

MODE_HELP = {
    DiscoveryMode.BUILD: "Products one developer could build a first version of.",
    DiscoveryMode.PROBLEMS: "Problems that existing products handle badly.",
    DiscoveryMode.EMERGING: "Ideas made practical by recent research, which is looked up first.",
    DiscoveryMode.CROSS: "A method from one field applied to a problem in another.",
}
PAGE_SIZE = 20


class DiscoverPage(Page):
    open_idea = Signal(int)
    save_idea = Signal(int)
    dismiss_idea = Signal(int)
    problem = Signal(str)

    def __init__(self, app: AppContext) -> None:
        super().__init__("Discover")
        self._app, self._limit = app, PAGE_SIZE
        form = Card()
        form.body.setSpacing(12)
        form.body.addWidget(label("What are you looking for?", "section"))
        self._modes = QButtonGroup(self)
        self.mode_buttons = {}
        for index, (mode, text) in enumerate(MODE_LABELS.items()):
            chip = button(text, kind="chip")
            chip.setCheckable(True)
            self._modes.addButton(chip, index)
            self.mode_buttons[mode] = chip
        form.body.addWidget(wrapping_row(*self.mode_buttons.values()))
        self._help = label("", "muted")
        form.body.addWidget(self._help)
        self._modes.idToggled.connect(self._show_help)
        self.mode_buttons[DiscoveryMode.BUILD].setChecked(True)

        form.body.addWidget(label("In which fields?", "section"))
        self.picker = CategoryPicker()
        form.body.addWidget(self.picker)
        self.new_category = QLineEdit()
        self.new_category.setPlaceholderText("Add your own field, such as Beekeeping")
        self.new_category.setFixedWidth(310)
        self.new_category.setMaxLength(80)
        self.new_category.returnPressed.connect(self._add_category)
        form.body.addLayout(row(self.new_category, button("Add field", self._add_category), 1))

        self.count = QSpinBox()
        self.count.setRange(1, 12)
        self.count.setValue(app.settings.ideas_per_run)
        self.count.setAccessibleName("Number of ideas")
        self.go = button("Find ideas", self._start, "primary")
        form.body.addLayout(row(label("How many?", wrap=False), self.count, 1, self.go))
        self.body.addWidget(form)

        self._heading = label("Suggestions", "section")
        self.body.addWidget(self._heading)
        self._list = QVBoxLayout()
        self._list.setSpacing(12)
        self.body.addLayout(self._list)
        self.reload_categories()

    def mode(self) -> DiscoveryMode:
        return list(MODE_LABELS)[self._modes.checkedId()]

    def _show_help(self, *_: object) -> None:
        if self._modes.checkedId() >= 0:
            self._help.setText(MODE_HELP[self.mode()])

    def reload_categories(self, also: int | None = None) -> None:
        """Redraw the fields, keeping the current choice."""
        categories = self._app.repo.categories()
        chosen = set(self.picker.selected()) or {c.id for c in categories if c.favorite}
        self.picker.set_categories(categories, chosen | ({also} if also else set()))

    def _add_category(self) -> None:
        try:
            category = self._app.ideas.add_category(self.new_category.text())
        except UserFacingError as exc:
            self.problem.emit(str(exc))
            return
        self.new_category.clear()
        self.reload_categories(category.id)

    def _start(self) -> None:
        chosen = self.picker.selected()
        if not chosen:
            self.problem.emit("Choose at least one field first.")
            return
        self._app.ideas.set_favorites(chosen)
        if not self._app.start_discovery(self.mode(), chosen, self.count.value()):
            self.problem.emit("IdeaForge is already looking for ideas.")
        self.update_busy()

    def update_busy(self) -> None:
        busy = self._app.jobs.is_active("discover")
        self.go.setEnabled(not busy)
        self.go.setText("Looking…" if busy else "Find ideas")

    def refresh(self) -> None:
        self.update_busy()
        clear(self._list)
        waiting = IdeaFilter(saved=False, dismissed=False)
        ideas, total = self._app.repo.find_ideas(waiting, self._limit), self._app.repo.count_ideas(waiting)
        self._heading.setText(f"Suggestions ({total})" if total else "Suggestions")
        for idea in ideas:
            card = IdeaCard(idea)
            card.opened.connect(self.open_idea)
            card.saved.connect(self.save_idea)
            card.dismissed.connect(self.dismiss_idea)
            self._list.addWidget(card)
        if not ideas:
            self._list.addWidget(label(
                "New ideas appear here one by one. Save the good ones to your vault and dismiss the rest: "
                "dismissed ideas won't be suggested again.", "muted"))
        elif total > len(ideas):
            self._list.addLayout(row(button("Show more", self._more), 1))

    def _more(self) -> None:
        self._limit += PAGE_SIZE
        self.refresh()
