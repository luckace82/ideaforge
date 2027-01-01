"""Render every page with sample data, for checking the design by eye.

Run: xvfb-run -a .venv/bin/python scripts/screenshots.py OUTPUT_FOLDER [WIDTH HEIGHT]
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from ideaforge.main import _provide_xcb_cursor

_provide_xcb_cursor()
from PySide6.QtWidgets import QApplication

from conftest import FakeProvider, FakeSearch
from ideaforge.context import AppContext
from ideaforge.core.jobs import JobContext
from ideaforge.core.schemas import DiscoveryMode, IdeaStatus
from ideaforge.core.secrets import MemorySecretStore
from ideaforge.ui import theme
from ideaforge.ui.dialogs import IdeaDialog, ScheduleDialog
from ideaforge.ui.main_window import MainWindow

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
size = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (1180, 780)
qt = QApplication([])
theme.apply(qt)
with tempfile.TemporaryDirectory() as folder:
    app = AppContext(Path(folder) / "s.db", secrets=MemorySecretStore(), provider=FakeProvider(), search=FakeSearch())
    ctx = JobContext()
    cats = {c.name: c.id for c in app.repo.categories()}
    chosen = [cats["Agriculture"], cats["Healthcare and Biotechnology"], cats["Education"]]
    app.ideas.set_favorites(chosen)
    ids = app.discovery.discover(ctx, DiscoveryMode.BUILD, chosen, 7).idea_ids
    for i in ids[:3]:
        app.ideas.save(i)
    app.ideas.edit(ids[0], tags=["offline", "village"])
    app.ideas.set_status(ids[0], IdeaStatus.SHORTLISTED)
    app.research.research(ctx, ids[0])
    app.scheduler.add(name="Morning ideas", frequency="daily", time_of_day="08:30", mode="build", category_ids=chosen, count=4)
    app.scheduler.add(name="Weekend wildcards", frequency="weekly", weekdays=[5, 6], time_of_day="10:00", mode="cross",
                      category_ids=chosen[:1], count=2)
    window = MainWindow(app)
    window.resize(*size)
    window.show()

    def shoot(name, widget=window):
        for _ in range(30):
            qt.processEvents()
        qt.thread().msleep(150)
        qt.processEvents()
        widget.grab().save(str(out / f"{name}.png"))

    for name in ("dashboard", "discover", "vault", "research", "schedule", "settings"):
        window.show_page(name)
        shoot(name)
    settings = window.settings
    settings.provider.setCurrentIndex(settings.provider.findData("claude_code"))
    settings.account.setItemText(settings.account.count() - 1, "~/.claude-second")
    window.show_page("settings")
    shoot("settings_claude_code")
    settings.provider.setCurrentIndex(settings.provider.findData("claude"))
    shoot("settings_claude_api")
    window.research._asked = "village pump log"
    window.research._outcome = app.research.quick_search(ctx, "village pump log")
    window.show_page("research")
    window.research._show_results()
    shoot("research_results")
    window.show_page("vault")
    window.open_idea(ids[0])
    for tab, name in enumerate(("overview", "evaluation", "findings", "sources", "notes")):
        window.detail.tabs.setCurrentIndex(tab)
        shoot(f"detail_{name}")
    for name, dialog in (("dialog_idea", IdeaDialog(window, app, app.repo.get_idea(ids[0]))), ("dialog_schedule", ScheduleDialog(window, app))):
        dialog.show()
        shoot(name, dialog)
        dialog.close()
    print("platform:", qt.platformName(), "| window:", window.width(), "x", window.height())
    window.close()
    app.close()
