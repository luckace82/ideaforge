"""A small browser for reading sources inside the app.

Websites are untrusted, so this browser only opens http and https addresses, has
no downloads, refuses every permission request and forgets everything when left.
The engine is large, so it is loaded with the first link and removed afterwards.
"""
from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl, Signal
from PySide6.QtWidgets import QApplication, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from ..providers.search import is_web_url
from .widgets import button, open_externally, row

if TYPE_CHECKING:
    from PySide6.QtWebEngineCore import QWebEngineProfile
    from PySide6.QtWebEngineWidgets import QWebEngineView

log = logging.getLogger(__name__)


def create_view(parent: QWidget | None = None) -> tuple[QWebEngineView, QWebEngineProfile]:
    """A locked-down web view. Raises ImportError if the engine or one of its libraries is missing."""
    # The engine's graphics thread runs inside our process, so a graphics driver problem would
    # close the whole app. Drawing without the graphics card is fast enough for reading.
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView

    class SafePage(QWebEnginePage):
        def acceptNavigationRequest(self, url, kind, is_main_frame):  # noqa: N802 (Qt's name)
            return url.scheme() in ("http", "https") or (not is_main_frame and url.scheme() in ("about", "blob", "data"))

    # Without a name, a profile keeps cookies and cache in memory only. Qt owns it, so Python can't free it too early.
    profile = QWebEngineProfile(QApplication.instance())
    options = profile.settings()
    for name in ("JavascriptCanOpenWindows", "PluginsEnabled", "ScreenCaptureEnabled"):
        options.setAttribute(getattr(QWebEngineSettings.WebAttribute, name), False)
    options.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, True)
    view = QWebEngineView(parent)
    page = SafePage(profile, view)
    # Links that want a new window open in this one, where Back still works.
    page.newWindowRequested.connect(lambda request: page.load(request.requestedUrl()))
    page.permissionRequested.connect(lambda permission: permission.deny())
    view.setPage(page)
    return view, profile


class BrowserPage(QWidget):
    back = Signal()
    message = Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self.view: QWebEngineView | None = None
        self._profile: QWebEngineProfile | None = None
        self.address = QLineEdit()
        self.address.setPlaceholderText("Web address")
        self.address.returnPressed.connect(self._go)
        self.previous = button("‹", lambda: self.view and self.view.back())
        self.next = button("›", lambda: self.view and self.view.forward())
        self.previous.setToolTip("Previous page")
        self.next.setToolTip("Next page")
        bar = row(button("← Back to IdeaForge", self.back.emit, "link"), self.previous, self.next,
                  button("Reload", lambda: self.view and self.view.reload()), self.address,
                  button("Open in default browser", self._open_externally))
        bar.setStretch(4, 1)
        bar.setContentsMargins(20, 12, 20, 10)
        self.loading = QProgressBar()
        self.loading.setTextVisible(False)
        self.loading.setFixedHeight(3)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addLayout(bar)
        self._layout.addWidget(self.loading)
        self._layout.addStretch(0)

    def refresh(self) -> None:
        """Nothing here comes from the database."""

    def keep_position(self) -> None:
        """Nothing to keep."""

    def open(self, url: str) -> bool:
        """Show a page. Returns False if this computer can't run the browser."""
        if self.view is None:
            try:
                self.view, self._profile = create_view(self)
            except ImportError as exc:
                log.warning("The built-in browser isn't available: %s", exc)
                return False
            self._profile.downloadRequested.connect(self._refuse_download)
            action = self.view.page().action
            for control, kind in ((self.previous, "Back"), (self.next, "Forward")):
                control.setEnabled(False)
                action(getattr(self.view.page().WebAction, kind)).enabledChanged.connect(control.setEnabled)
            self.view.urlChanged.connect(self._show_address)
            self.view.loadStarted.connect(lambda: self.loading.setRange(0, 100))
            self.view.loadProgress.connect(self.loading.setValue)
            self.view.loadFinished.connect(lambda _ok: self.loading.setValue(0))
            self.view.renderProcessTerminated.connect(self._crashed)
            self._layout.addWidget(self.view, 1)
        self.address.setText(url)
        self.address.setCursorPosition(0)
        self.view.load(QUrl(url))
        self.view.setFocus()
        return True

    def leave(self) -> None:
        """Forget the page and free the engine's memory."""
        if self.view is None:
            return
        view, profile = self.view, self._profile
        self.view = self._profile = None
        self._layout.removeWidget(view)
        view.hide()
        view.stop()
        view.deleteLater()
        profile.deleteLater()  # second, because it has to outlive the page
        self.loading.setValue(0)

    def _go(self) -> None:
        text = self.address.text().strip()
        url = text if "://" in text else f"https://{text}"
        if is_web_url(url):
            self.open(url)
        else:
            self.message.emit("Enter a web address, such as example.com.", "error")

    def _show_address(self, url: QUrl) -> None:
        self.address.setText(url.toString())
        self.address.setCursorPosition(0)

    def _open_externally(self) -> None:
        open_externally(self.address.text())

    def _refuse_download(self, download) -> None:
        download.cancel()
        self.address.setText(download.url().toString())
        self.message.emit("This is a file, which can't be shown here. Choose Open in default browser to get it.", "info")

    def _crashed(self, status, _code) -> None:
        if self.view is not None and int(status.value) != 0:
            self.message.emit("The page stopped working. Choose Reload, or open it in your default browser.", "error")
