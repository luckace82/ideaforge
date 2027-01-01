"""Small building blocks shared by every page."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QLayout, QLayoutItem,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ..core.schemas import IdeaStatus
from ..database.models import Category, Idea
from ..providers.search import is_web_url
from . import theme

STATUS_LABELS = {
    IdeaStatus.SAVED: "Saved", IdeaStatus.SHORTLISTED: "Shortlisted", IdeaStatus.RESEARCHING: "Researching",
    IdeaStatus.PLANNED: "Planned", IdeaStatus.BUILDING: "Building", IdeaStatus.REJECTED: "Rejected"}


def label(text: str = "", role: str = "", wrap: bool = True, selectable: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # web and AI text must never be read as HTML
    widget.setWordWrap(wrap)
    if role:
        widget.setProperty("role", role)
    if selectable:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def set_role(widget: QWidget, name: str, value: str) -> None:
    """Change a style property and redraw."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def button(text: str, on_click: Callable[[], Any] | None = None, kind: str = "") -> QPushButton:
    # "&" would otherwise become a keyboard mnemonic and disappear.
    widget = QPushButton(text.replace("&", "&&"))
    if kind:
        widget.setProperty("kind", kind)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if on_click:
        widget.clicked.connect(lambda _=False: on_click())
    return widget


def row(*items: QWidget | int, spacing: int = 8) -> QHBoxLayout:
    """Lay widgets side by side. An int adds that much stretch."""
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for item in items:
        layout.addStretch(item) if isinstance(item, int) else layout.addWidget(item)
    return layout


def wrapping_row(*items: QWidget) -> QWidget:
    """Like row(), but continues on the next line when the window is narrow."""
    holder = QWidget()
    flow = FlowLayout(holder)
    for item in items:
        flow.addWidget(item)
    policy = holder.sizePolicy()
    policy.setHeightForWidth(True)
    holder.setSizePolicy(policy)
    return holder


def heading(text: QWidget, *actions: QWidget) -> QHBoxLayout:
    """Text that takes all free width, followed by buttons."""
    layout = row(text, *actions)
    layout.setStretch(0, 1)
    return layout


def clear(layout: QLayout) -> None:
    while (item := layout.takeAt(0)) is not None:
        if widget := item.widget():
            widget.hide()
            widget.deleteLater()
        elif inner := item.layout():
            clear(inner)


def short(text: str, limit: int = 190) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def when(moment: datetime | None, now: datetime | None = None) -> str:
    """Today 09:00, Tomorrow 09:00, or Mon 4 Jan, 09:00, in local time."""
    if moment is None:
        return "Never"
    local = moment.astimezone()
    today = (now or datetime.now().astimezone()).astimezone().date()
    days = (local.date() - today).days
    name = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(days)
    if name:
        return f"{name} {local:%H:%M}"
    year = f" {local.year}" if local.year != today.year else ""
    return f"{local:%a} {local.day} {local:%b}{year}, {local:%H:%M}"


# The window puts its own browser here. It returns False to leave a link to the default browser.
open_inside: Callable[[str], bool] | None = None


def open_url(url: str) -> None:
    if is_web_url(url) and not (open_inside and open_inside(url)):
        open_externally(url)


def open_externally(url: str) -> None:
    if is_web_url(url):
        QDesktopServices.openUrl(QUrl(url))


# ---- background helper ----

class _Done(QObject):
    signal = Signal(object)


class _Task(QRunnable):
    def __init__(self, work: Callable[[], Any], done: _Done) -> None:
        super().__init__()
        self._work, self._done = work, done

    def run(self) -> None:
        try:
            result = self._work()
        except Exception as exc:  # handed to the callback
            result = exc
        try:
            self._done.signal.emit(result)
        except RuntimeError:
            pass  # the window closed meanwhile


def in_background(owner: QObject, work: Callable[[], Any], then: Callable[[Any], None]) -> None:
    """Run quick network checks off the UI thread. `then` must be a method of a QObject."""
    done = _Done(owner)
    done.signal.connect(then, Qt.ConnectionType.QueuedConnection)
    done.signal.connect(done.deleteLater, Qt.ConnectionType.QueuedConnection)
    QThreadPool.globalInstance().start(_Task(work, done))


# ---- layout ----

class FlowLayout(QLayout):
    """Places widgets left to right and wraps them like words."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect: QRect, apply: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            if item.isEmpty():  # hidden
                continue
            hint = item.sizeHint()
            if x > rect.x() and x + hint.width() > rect.right() + 1:
                x, y, line = rect.x(), y + line + self.spacing(), 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.spacing()
            line = max(line, hint.height())
        return y + line - rect.y()


class Card(QFrame):
    def __init__(self, title: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(8)
        if title:
            self.body.addWidget(label(title, "section"))


class Page(QScrollArea):
    """A scrolling page. Subclasses fill `self.body` and implement refresh()."""

    def __init__(self, title: str = "") -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer = QWidget()
        outer.setObjectName("page")
        across = QHBoxLayout(outer)
        across.setContentsMargins(28, 24, 28, 28)
        inner = QWidget()
        inner.setMaximumWidth(1120)
        across.addWidget(inner, 1)
        across.addStretch(0)
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(14)
        self.body.setAlignment(Qt.AlignmentFlag.AlignTop)
        if title:
            self.title = label(title, "title")
            self.body.addWidget(self.title)
        self.setWidget(outer)

    def refresh(self) -> None:
        pass

    def keep_position(self) -> None:
        """Call before refresh() to stay at the same place afterwards."""
        position = self.verticalScrollBar().value()
        # Passing self cancels the call if the page is gone by then.
        QTimer.singleShot(0, self, lambda: self.verticalScrollBar().setValue(position))


class Banner(QFrame):
    """A message with an optional action. Hidden until show_message() is called."""

    def __init__(self, closable: bool = True) -> None:
        super().__init__()
        self.setObjectName("banner")
        self._text = label()
        self._action = button("", self._run, "link")
        self._callback: Callable[[], Any] | None = None
        layout = row(self._text, self._action)
        layout.setContentsMargins(14, 9, 9, 9)
        layout.setStretch(0, 1)
        if closable:
            layout.addWidget(button("Close", self.hide, "link"))
        self.setLayout(layout)
        self.hide()

    def show_message(self, text: str, kind: str = "info", action: str = "",
                     callback: Callable[[], Any] | None = None) -> None:
        self._text.setText(text)
        self._action.setText(action)
        self._action.setVisible(bool(action))
        self._callback = callback
        set_role(self, "kind", kind)
        self.show()

    def text(self) -> str:
        return self._text.text()

    def _run(self) -> None:
        callback, self._callback = self._callback, None
        self.hide()
        if callback:
            callback()


class RatingBar(QWidget):
    """Five segments, filled up to the rating."""

    def __init__(self, value: int) -> None:
        super().__init__()
        self._value = value
        self.setFixedSize(104, 10)
        self.setAccessibleName(f"{value} out of 5")

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(5):
            painter.setBrush(QColor(theme.ACCENT if i < self._value else theme.BORDER))
            painter.drawRoundedRect(i * 21, 1, 18, 8, 3, 3)


class CategoryPicker(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._flow = FlowLayout(self)
        self._chips: dict[int, QPushButton] = {}
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_categories(self, categories: Iterable[Category], selected: Iterable[int]) -> None:
        clear(self._flow)
        self._chips.clear()
        chosen = set(selected)
        for category in categories:
            chip = button(category.name, self.changed.emit, "chip")
            chip.setCheckable(True)
            chip.setChecked(category.id in chosen)
            self._chips[category.id] = chip
            self._flow.addWidget(chip)
        self._fit()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        # Some parent layouts ignore height-for-width, so reserve the height explicitly.
        height = self._flow.heightForWidth(max(self.width(), 1))
        if height != self.minimumHeight():
            self.setMinimumHeight(height)

    def selected(self) -> list[int]:
        return [i for i, chip in self._chips.items() if chip.isChecked()]

    def select(self, ids: Iterable[int]) -> None:
        wanted = set(ids)
        for i, chip in self._chips.items():
            chip.setChecked(i in wanted)


class IdeaCard(Card):
    """One idea in a list."""

    opened = Signal(int)
    saved = Signal(int)
    dismissed = Signal(int)

    def __init__(self, idea: Idea, compact: bool = False) -> None:
        super().__init__()
        self.idea_id = idea.id
        title = button(idea.title, lambda: self.opened.emit(idea.id), "title")
        # Let long titles shrink with the window instead of forcing it wider.
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        title.setToolTip(idea.title)
        top = row(title)
        top.setStretch(0, 1)
        if idea.score is not None:
            score = label(str(idea.score), "score", wrap=False)
            score.setToolTip("Overall AI estimate out of 100")
            score.setAccessibleName(f"Score {idea.score} out of 100")
            top.addWidget(score)
        self.body.addLayout(top)
        if idea.problem and not compact:
            self.body.addWidget(label(short(idea.problem)))
        facts = [c.name for c in idea.categories]
        if idea.saved:
            facts.insert(0, STATUS_LABELS.get(IdeaStatus(idea.status), idea.status))
        facts += [f"#{t.name}" for t in idea.tags]
        if idea.researched_at:
            facts.append("Researched")
        detail = label("  ·  ".join(facts), "small")
        if compact:
            self.body.addWidget(detail)
            self.body.setContentsMargins(12, 9, 12, 9)
            self.body.setSpacing(3)
            return
        actions = row(detail)
        actions.setStretch(0, 1)
        if idea.dismissed:
            actions.addWidget(button("Bring back", lambda: self.saved.emit(idea.id)))
        elif not idea.saved:
            actions.addWidget(button("Dismiss", lambda: self.dismissed.emit(idea.id)))
            actions.addWidget(button("Save", lambda: self.saved.emit(idea.id)))
        self.body.addLayout(actions)


class WheelGuard(QObject):
    """Stops scrolling a page from changing a setting that happens to be under the pointer."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()
            return True
        return False


def guard_wheel(parent: QWidget) -> None:
    """Protect the choice and number fields inside `parent`.

    Never filter the events of the whole application in Python instead: the browser engine
    sends events for objects that are still being built, and wrapping those crashes the app.
    """
    guard = WheelGuard(parent)
    for kind in (QComboBox, QAbstractSpinBox):
        for field in parent.findChildren(kind):
            field.installEventFilter(guard)
