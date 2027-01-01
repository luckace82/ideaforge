"""Runs the real browser engine against a web server on this computer."""
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt, QUrl

from ideaforge.ui import browser as browser_module
from ideaforge.ui import widgets
from ideaforge.ui.main_window import MainWindow

PAGES = {
    "/": ("text/html", b"<title>First</title><a href=/second target=_blank style='display:block;height:300px'>go</a>"),
    "/second": ("text/html", b"<title>Second</title>"),
    "/paper": ("application/octet-stream", b"data"),
}


@pytest.fixture(scope="module")
def site():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            kind, body = PAGES.get(self.path, ("text/plain", b""))
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Set-Cookie", "seen=1")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def window(qtbot, app):
    window = MainWindow(app)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    yield window
    window.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def outside(monkeypatch):
    opened = []
    monkeypatch.setattr(widgets.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    return opened


def titled(qtbot, page, title):
    qtbot.waitUntil(lambda: page.view is not None and page.view.title() == title, timeout=20000)


def test_links_open_inside(qtbot, window, site, outside):
    window.show_page("research")
    page = window.browser
    assert page.view is None  # the engine isn't loaded before it is needed
    widgets.open_url(site + "/")
    assert window.current() == "browser" and not outside
    titled(qtbot, page, "First")
    qtbot.wait(300)
    qtbot.mouseClick(page.view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(60, 100))
    titled(qtbot, page, "Second")  # a link for a new window stays in this one
    assert page.address.text() == site + "/second"
    qtbot.waitUntil(page.previous.isEnabled)
    page.previous.click()
    titled(qtbot, page, "First")
    page.view.load(QUrl("file:///etc/passwd"))
    qtbot.wait(500)
    assert page.view.url().scheme() == "http"
    page._open_externally()
    assert outside == [site + "/"]
    page.back.emit()
    assert window.current() == "research" and page.view is None


def test_files_and_bad_addresses(qtbot, window, site):
    widgets.open_url(site + "/")
    titled(qtbot, window.browser, "First")
    window.browser.address.setText(site + "/paper")
    window.browser._go()
    qtbot.waitUntil(lambda: "can't be shown here" in window.banner.text(), timeout=20000)
    assert window.browser.address.text() == site + "/paper"
    window.browser.address.setText("file:///etc/passwd")
    window.browser._go()
    assert "Enter a web address" in window.banner.text()


def test_nothing_is_remembered(qtbot, window, site):
    widgets.open_url(site + "/")
    titled(qtbot, window.browser, "First")
    profile = window.browser._profile
    assert profile.isOffTheRecord()
    window.show_page("vault")
    widgets.open_url(site + "/")
    assert window.browser._profile is not profile


def test_default_browser_when_chosen_or_needed(window, app, outside, monkeypatch):
    app.settings.open_links_inside = False
    widgets.open_url("https://a.example/")
    app.settings.open_links_inside = True

    def missing(parent=None):
        raise ImportError("libnss3.so")
    monkeypatch.setattr(browser_module, "create_view", missing)
    widgets.open_url("https://b.example/")
    assert outside == ["https://a.example/", "https://b.example/"] and window.current() == "dashboard"


def test_complete_app_opens_links():
    """Started like the real app, in its own process, because a fault here ends the process."""
    done = subprocess.run([sys.executable, str(Path(__file__).parent.parent / "app.py"), "--check-browser"],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "3 of 3 pages opened" in done.stdout, done.stdout + done.stderr
