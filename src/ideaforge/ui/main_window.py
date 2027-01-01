"""The window: navigation, background-job bar and messages."""
from __future__ import annotations

from functools import partial
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from ..context import AppContext
from ..core import events
from ..core.jobs import ACTIVE, JobInfo
from ..providers.base import ProviderStatus
from . import widgets
from .browser import BrowserPage
from .dashboard import DashboardPage
from .dialogs import IdeaDialog
from .discovery import DiscoverPage
from .idea_detail import IdeaDetailPage
from .idea_vault import VaultPage
from .research import ResearchPage
from .schedule import SchedulePage
from .settings import SettingsPage
from .widgets import Banner, Page, button, in_background, label, row

NAVIGATION = [("dashboard", "Dashboard"), ("discover", "Discover"), ("vault", "Idea Vault"),
              ("research", "Research"), ("schedule", "Schedule"), ("settings", "Settings")]
# Which pages show data touched by each event.
AFFECTED = {
    events.IDEAS_CHANGED: {"dashboard", "discover", "vault", "research", "detail"},
    events.CATEGORIES_CHANGED: {"dashboard", "vault", "schedule", "settings"},
    events.SCHEDULES_CHANGED: {"dashboard", "schedule"},
    events.SETTINGS_CHANGED: set(),
    events.JOB_UPDATED: set(),
}


class BusBridge(QObject):
    """Carries events from worker threads onto the UI thread."""

    happened = Signal(str, object)

    def __init__(self, bus: events.EventBus, parent: QObject) -> None:
        super().__init__(parent)
        self._stops = [bus.subscribe(name, partial(self._forward, name)) for name in events.ALL_EVENTS]

    def _forward(self, name: str, payload: Any) -> None:
        self.happened.emit(name, payload)

    def stop(self) -> None:
        for unsubscribe in self._stops:
            unsubscribe()


class MainWindow(QMainWindow):
    def __init__(self, app: AppContext) -> None:
        super().__init__()
        self._app = app
        self.setWindowTitle("IdeaForge")
        self.resize(1180, 780)
        self.setMinimumSize(720, 480)
        self._came_from = self._before_browser = "dashboard"
        self._stale: set[str] = set()

        self.dashboard, self.discover, self.vault = DashboardPage(app), DiscoverPage(app), VaultPage(app)
        self.research, self.schedule = ResearchPage(app), SchedulePage(app)
        self.settings, self.detail = SettingsPage(app), IdeaDetailPage(app)
        self.browser = BrowserPage()
        self.pages: dict[str, Page | BrowserPage] = {
            "dashboard": self.dashboard, "discover": self.discover, "vault": self.vault,
            "research": self.research, "schedule": self.schedule, "settings": self.settings,
            "detail": self.detail, "browser": self.browser}
        self._stale = set(self.pages)
        self.stack = QStackedWidget()
        for page in self.pages.values():
            self.stack.addWidget(page)

        self.banner = Banner()
        self._banner_timer = QTimer(self)
        self._banner_timer.setSingleShot(True)
        self._banner_timer.timeout.connect(self.banner.hide)
        self.ai_banner = Banner()
        self._job_bar = self._build_job_bar()

        banners = QVBoxLayout()
        banners.setContentsMargins(28, 12, 28, 0)
        banners.addWidget(self.ai_banner)
        banners.addWidget(self.banner)
        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        content.addLayout(banners)
        content.addWidget(self.stack, 1)
        content.addWidget(self._job_bar)
        root = QWidget()
        across = QHBoxLayout(root)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(0)
        across.addWidget(self._build_sidebar())
        across.addLayout(content, 1)
        self.setCentralWidget(root)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(80)
        self._refresh_timer.timeout.connect(self._refresh_visible)
        self._bridge = BusBridge(app.bus, self)
        self._bridge.happened.connect(self._on_event, Qt.ConnectionType.QueuedConnection)
        self._connect_pages()
        widgets.guard_wheel(self)
        self._shortcuts()
        self.show_page("dashboard")
        self.check_ai()

    # ---- building ----

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(184)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(10, 20, 10, 14)
        layout.setSpacing(3)
        brand = label("IdeaForge", wrap=False)
        brand.setObjectName("brand")
        layout.addWidget(brand)
        self._nav = QButtonGroup(self)
        self.nav_buttons: dict[str, QPushButton] = {}
        for number, (name, text) in enumerate(NAVIGATION, 1):
            item = button(text, partial(self.show_page, name))
            item.setCheckable(True)
            item.setToolTip(QKeySequence(f"Ctrl+{number}").toString(QKeySequence.SequenceFormat.NativeText))
            self._nav.addButton(item)
            self.nav_buttons[name] = item
            layout.addWidget(item)
        layout.addStretch(1)
        return side

    def _build_job_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("jobbar")
        self.job_text = label("", wrap=False)
        self._job_progress = QProgressBar()
        self._job_progress.setRange(0, 0)
        self._job_progress.setTextVisible(False)
        self._job_progress.setFixedWidth(120)
        self._job_key = ""
        self.job_stop = button("Stop", lambda: self._app.jobs.cancel(self._job_key))
        layout = row(self._job_progress, self.job_text, 1, self.job_stop, spacing=14)
        layout.setContentsMargins(28, 8, 28, 8)
        bar.setLayout(layout)
        bar.hide()
        return bar

    def _connect_pages(self) -> None:
        for page in (self.dashboard, self.discover):
            page.dismiss_idea.connect(self._dismiss)
        for page in (self.dashboard, self.discover, self.vault):
            page.save_idea.connect(self._save)
        for page in (self.dashboard, self.discover, self.vault, self.research, self.detail):
            page.open_idea.connect(self.open_idea)
        for page in (self.discover, self.research, self.schedule):
            page.problem.connect(lambda text: self.notify(text, "error"))
        for page in (self.detail, self.settings):
            page.message.connect(self.notify)
        self.dashboard.go_to.connect(self.show_page)
        self.vault.add_idea.connect(self.add_idea)
        self.research.add_idea.connect(self.add_idea)
        self.browser.message.connect(self.notify)
        self.browser.back.connect(lambda: self.show_page(self._before_browser))
        widgets.open_inside = self._open_link
        self.detail.back.connect(lambda: self.show_page(self._came_from))

    def _shortcuts(self) -> None:
        for number, (name, _) in enumerate(NAVIGATION, 1):
            QShortcut(QKeySequence(f"Ctrl+{number}"), self, partial(self.show_page, name))
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search)
        QShortcut(QKeySequence("Ctrl+N"), self, self.add_idea)
        QShortcut(QKeySequence("Ctrl+Q"), self, self.close)

    # ---- navigation ----

    def current(self) -> str:
        return next(name for name, page in self.pages.items() if page is self.stack.currentWidget())

    def show_page(self, name: str) -> None:
        self.detail.save_notes()
        if name in self._stale:
            self.pages[name].refresh()
            self._stale.discard(name)
        self.stack.setCurrentWidget(self.pages[name])
        self.browser.leave()
        if name in self.nav_buttons:
            self.nav_buttons[name].setChecked(True)

    def open_idea(self, idea_id: int) -> None:
        if self.current() != "detail":
            self._came_from = self.current()
        self.detail.show_idea(idea_id)
        self._stale.discard("detail")
        self.stack.setCurrentWidget(self.detail)
        self.browser.leave()

    def _open_link(self, url: str) -> bool:
        if not self._app.settings.open_links_inside or not self.browser.open(url):
            return False
        if self.current() != "browser":
            self._before_browser = self.current()
        self.stack.setCurrentWidget(self.browser)
        return True

    def _focus_search(self) -> None:
        self.show_page("vault")
        self.vault.search.setFocus()
        self.vault.search.selectAll()

    def add_idea(self, problem: str = "") -> None:
        dialog = IdeaDialog(self, self._app, problem=problem)
        if dialog.exec() and dialog.idea_id:
            self.open_idea(dialog.idea_id)

    # ---- messages and actions ----

    def notify(self, text: str, kind: str = "info", action: str = "", callback: Any = None) -> None:
        self.banner.show_message(text, kind, action, callback)
        if kind == "error":
            self._banner_timer.stop()  # errors stay until closed
        else:
            self._banner_timer.start(8000)

    def _save(self, idea_id: int) -> None:
        self._app.ideas.save(idea_id)
        self.notify("Saved to your vault.", "success", "Open", lambda: self.open_idea(idea_id))

    def _dismiss(self, idea_id: int) -> None:
        self._app.ideas.dismiss(idea_id)
        self.notify("Dismissed. It won't be suggested again.", "info", "Undo",
                    lambda: self._app.ideas.undo_dismiss(idea_id))

    # ---- AI readiness ----

    def check_ai(self) -> None:
        in_background(self, self._app.provider.status, self._show_ai_status)

    @Slot(object)
    def _show_ai_status(self, status: object) -> None:
        if not isinstance(status, ProviderStatus) or status.ready:
            self.ai_banner.hide()
        elif status.can_start and self._app.settings.autostart_ollama:
            self.ai_banner.hide()  # it will start by itself when needed
        else:
            self.ai_banner.show_message(
                f"{status.message} You can still browse and edit your ideas.", "info", "Open Settings",
                lambda: self.show_page("settings"))

    # ---- events ----

    @Slot(str, object)
    def _on_event(self, name: str, payload: Any) -> None:
        self._stale |= AFFECTED[name]
        if name == events.JOB_UPDATED:
            self._on_job(payload)
        elif name == events.SETTINGS_CHANGED:
            self.check_ai()
        elif name == events.CATEGORIES_CHANGED:
            self.discover.reload_categories()
        self._refresh_timer.start()

    def _refresh_visible(self) -> None:
        name = self.current()
        if name in self._stale:
            self._stale.discard(name)
            page = self.pages[name]
            page.keep_position()
            page.refresh()

    def _on_job(self, info: JobInfo) -> None:
        active = self._app.jobs.active()
        self._job_bar.setVisible(bool(active))
        if active:
            running = next((j for j in active if j.state == "running"), active[0])
            self._job_key = running.key
            waiting = f"  ({len(active) - 1} waiting)" if len(active) > 1 else ""
            self.job_text.setText(f"{running.title}: {running.message}{waiting}")
        self.discover.update_busy()
        self.research.update_busy()
        self.detail.update_busy()
        if info.key.startswith("schedule:"):
            self._stale.add("schedule")
        if info.state in ACTIVE:
            return
        self.research.job_finished(info)
        if info.state == "failed":
            self.notify(info.message, "error")
            self.check_ai()
        elif info.state == "cancelled":
            self.notify("Stopped. Anything already found was kept.")
        elif info.key == "discover" or info.key.startswith("schedule:"):
            self._announce(info)
        elif info.key.startswith("research:"):
            idea_id = int(info.key.split(":")[1])
            self.notify("Research finished.", "success", "Open", lambda: self._open_research(idea_id))

    def _announce(self, info: JobInfo) -> None:
        if info.result is None:
            return
        found = len(info.result.idea_ids)
        text = f"Found {found} new idea{'' if found == 1 else 's'}."
        if info.result.duplicates:
            text += f" Skipped {info.result.duplicates} you've seen before."
        if info.result.warning:
            text += f" {info.result.warning}"
        self.notify(text, "success", "See them", lambda: self.show_page("discover"))

    def _open_research(self, idea_id: int) -> None:
        if self._app.repo.get_idea(idea_id):
            self.open_idea(idea_id)
            self.detail.tabs.setCurrentIndex(2)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.detail.save_notes()
        self._bridge.stop()
        self.browser.leave()
        widgets.open_inside = None
        super().closeEvent(event)
