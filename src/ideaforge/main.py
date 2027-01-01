"""Program entry point."""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import logging
import signal
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from .core.config import asset, data_dir

SOCKET = "ideaforge-single-instance"


def _provide_xcb_cursor() -> None:
    """Qt needs libxcb-cursor0 on X11 and Ubuntu doesn't install it. Use our copy if it's missing."""
    if ctypes.util.find_library("xcb-cursor"):
        return
    bundled = asset("lib/libxcb-cursor.so.0")
    if bundled.exists():
        try:
            ctypes.CDLL(str(bundled), mode=ctypes.RTLD_GLOBAL)
        except OSError as exc:
            logging.warning("Could not load %s: %s", bundled, exc)


def _log_to_file(folder: Path) -> None:
    handler = RotatingFileHandler(folder / "ideaforge.log", maxBytes=500_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    for noisy in ("httpx", "httpcore", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ideaforge", description="Discover, research and organize ideas.")
    parser.add_argument("--version", action="version", version=f"IdeaForge {__version__}")
    parser.add_argument("--check", action="store_true", help="check the setup without opening a window")
    parser.add_argument("--check-browser", action="store_true", help="check that the built-in browser works")
    args, qt_args = parser.parse_known_args(argv)
    if args.check:
        return check_setup()
    if args.check_browser:
        return check_browser()
    if sys.platform.startswith("linux"):
        _provide_xcb_cursor()

    from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .context import AppContext
    from .core.jobs import UserFacingError
    from .ui import theme
    from .ui.main_window import MainWindow
    from .ui.widgets import install_wheel_guard

    # The built-in browser is loaded later and needs this to be set first.
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    qt = QApplication([sys.argv[0], *qt_args])
    qt.setApplicationName("IdeaForge")
    qt.setApplicationVersion(__version__)
    qt.setDesktopFileName("ideaforge")
    qt.setWindowIcon(QIcon(str(asset("ideaforge.svg"))))
    theme.apply(qt)
    install_wheel_guard(qt)

    folder = data_dir()
    # One window per data folder. A second launch brings the first one forward.
    name = f"{SOCKET}-{abs(hash_text(str(folder)))}"
    probe = QLocalSocket()
    probe.connectToServer(name)
    if probe.waitForConnected(300):
        probe.disconnectFromServer()
        return 0
    QLocalServer.removeServer(name)  # left over from a crash
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)

    _log_to_file(folder)
    try:
        context = AppContext()
    except UserFacingError as exc:
        QMessageBox.critical(None, "IdeaForge", str(exc))
        return 1
    except Exception as exc:
        logging.exception("Startup failed")
        QMessageBox.critical(None, "IdeaForge", f"IdeaForge couldn't open its database in {folder}.\n\n{exc}")
        return 1
    window = MainWindow(context)

    def come_forward() -> None:
        while (client := server.nextPendingConnection()) is not None:
            client.close()
        window.setWindowState(window.windowState() & ~window.windowState().WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    server.newConnection.connect(come_forward)
    signal.signal(signal.SIGTERM, lambda *_: qt.quit())
    signal.signal(signal.SIGINT, lambda *_: qt.quit())
    wake = QTimer()  # lets Python notice signals while Qt is idle
    wake.timeout.connect(lambda: None)
    wake.start(1000)
    window.show()
    QTimer.singleShot(0, context.scheduler.start)
    try:
        return qt.exec()
    finally:
        window.detail.save_notes()
        window.browser.leave()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        context.close()


def check_setup() -> int:
    """Print what works. Useful after installing."""
    import keyring

    from .context import AppContext

    context = AppContext()
    try:
        status = context.provider.status()
        print(f"IdeaForge {__version__}")
        print(f"Database: {context.repo.path} ({context.repo.count_ideas()} saved ideas)")
        print(f"AI: {context.provider.name}: {status.message}")
        print(f"Keyring: {keyring.get_keyring().name}")
        print(f"Files: {'complete' if asset('ui/check.svg').exists() else 'MISSING'}")
    finally:
        context.close()
    return 0


def check_browser() -> int:
    """Load a page from this computer in the built-in browser and report how it is protected."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    if sys.platform.startswith("linux"):
        _provide_xcb_cursor()
    from PySide6.QtCore import QCoreApplication, Qt, QTimer, QUrl
    from PySide6.QtWidgets import QApplication

    from .ui.browser import create_view

    class Page(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (the library's name)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>no</title><script>document.title = 'scripts ' + 'run'</script>")

        def log_message(self, *_args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    qt = QApplication(sys.argv[:1])
    try:
        view, profile = create_view()
    except ImportError as exc:
        print(f"Browser: not available ({exc})")
        return 1
    result: list[str] = []

    def done(loaded: bool) -> None:
        result.append(view.title() if loaded else "")
        result.append(_browser_protection(view.page().renderProcessPid()))
        qt.quit()

    view.loadFinished.connect(done)
    view.load(QUrl(f"http://127.0.0.1:{server.server_port}/"))
    view.show()
    QTimer.singleShot(20000, qt.quit)
    qt.exec()
    server.shutdown()
    view.deleteLater()
    profile.deleteLater()
    QTimer.singleShot(300, qt.quit)
    qt.exec()
    works = result[:1] == ["scripts run"]
    print(f"Browser: {'works' if works else 'FAILED'}")
    print(f"Protection: {result[1] if len(result) > 1 else 'unknown'}")
    return 0 if works else 1


def _browser_protection(pid: int) -> str:
    """Which of Chromium's two sandbox layers hold the process that runs websites."""
    if not sys.platform.startswith("linux"):
        return "managed by the system"
    try:
        filtered = "Seccomp:\t2" in Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return "unknown"
    try:
        isolated = Path(f"/proc/{pid}/ns/user").readlink() != Path("/proc/self/ns/user").readlink()
    except PermissionError:
        isolated = True  # another user namespace, so we may not look
    layers = [name for name, on in (("process isolation", isolated), ("system call filter", filtered)) if on]
    return " and ".join(layers) or "NONE"


def hash_text(text: str) -> int:
    """Stable across runs, unlike hash()."""
    import zlib

    return zlib.crc32(text.encode())
