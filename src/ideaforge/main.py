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
    args, qt_args = parser.parse_known_args(argv)
    if args.check:
        return check_setup()
    if sys.platform.startswith("linux"):
        _provide_xcb_cursor()

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .context import AppContext
    from .core.jobs import UserFacingError
    from .ui import theme
    from .ui.main_window import MainWindow
    from .ui.widgets import install_wheel_guard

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


def hash_text(text: str) -> int:
    """Stable across runs, unlike hash()."""
    import zlib

    return zlib.crc32(text.encode())
