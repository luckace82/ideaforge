"""Clicks through the real window, with the AI and the network replaced."""
import threading

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QPushButton

from ideaforge.core.jobs import JobContext
from ideaforge.core.schemas import DiscoveryMode, IdeaStatus
from ideaforge.database.repository import IdeaFilter, Repository
from ideaforge.ui import dialogs, idea_detail, widgets
from ideaforge.ui.dialogs import IdeaDialog, ScheduleDialog
from ideaforge.ui.main_window import MainWindow
from ideaforge.ui.widgets import IdeaCard


@pytest.fixture
def window(qtbot, app):
    window = MainWindow(app)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    return window


def press(qtbot, parent, text):
    found = [b for b in parent.findChildren(QPushButton) if b.text() == text and not b.isHidden()]
    assert found, f"no button “{text}”"
    qtbot.mouseClick(found[0], Qt.MouseButton.LeftButton)


def texts(parent):
    return "\n".join(x.text() for x in parent.findChildren(QLabel) if not x.isHidden())


def cards(page):
    return [c for c in page.findChildren(IdeaCard) if not c.isHidden()]


def idle(qtbot, app):
    qtbot.waitUntil(lambda: not app.jobs.active(), timeout=5000)
    qtbot.wait(250)


def test_discover_save_dismiss_and_undo(qtbot, app, window, cats):
    press(qtbot, window, "Discover")
    press(qtbot, window.discover, "Find ideas")
    assert "at least one field" in window.banner.text()
    press(qtbot, window.discover, "Agriculture")
    window.discover.count.setValue(3)
    press(qtbot, window.discover, "Find ideas")
    idle(qtbot, app)
    assert len(cards(window.discover)) == 3
    assert "Found 3 new ideas." in window.banner.text()
    assert window.discover.go.isEnabled() and window._job_bar.isHidden()
    assert [c.name for c in app.repo.categories() if c.favorite] == ["Agriculture"]

    press(qtbot, cards(window.discover)[0], "Save")
    qtbot.waitUntil(lambda: len(cards(window.discover)) == 2)
    assert app.repo.count_ideas() == 1
    press(qtbot, cards(window.discover)[0], "Dismiss")
    qtbot.waitUntil(lambda: len(cards(window.discover)) == 1)
    press(qtbot, window.banner, "Undo")
    qtbot.waitUntil(lambda: len(cards(window.discover)) == 2)


def test_progress_and_stop(qtbot, app, window, cats, provider):
    gate = threading.Event()
    provider.before = lambda: gate.wait(5)
    window.discover.picker.select([cats["Education"]])
    window.show_page("discover")
    press(qtbot, window.discover, "Find ideas")
    qtbot.waitUntil(lambda: "Looking for ideas" in window.job_text.text())
    assert not window._job_bar.isHidden() and not window.discover.go.isEnabled()
    press(qtbot, window._job_bar, "Stop")
    gate.set()
    idle(qtbot, app)
    assert "Stopped" in window.banner.text()


def test_offline_ai_shows_the_reason_and_keeps_browsing(qtbot, app, window, cats, provider):
    app.ideas.create(title="Kept idea")
    provider.ready = False
    window.discover.picker.select([cats["Education"]])
    window.show_page("discover")
    press(qtbot, window.discover, "Find ideas")
    idle(qtbot, app)
    assert window.banner.text() == "Fake is offline."
    qtbot.waitUntil(lambda: not window.ai_banner.isHidden())
    window.show_page("vault")
    assert len(cards(window.vault)) == 1


def test_add_category_from_discover(qtbot, app, window):
    window.show_page("discover")
    window.discover.new_category.setText("R&D tools")
    press(qtbot, window.discover, "Add field")
    chosen = window.discover.picker.selected()
    assert [c.name for c in app.repo.categories() if c.id in chosen] == ["R&D tools"]
    window.discover.new_category.setText("r&d TOOLS")
    press(qtbot, window.discover, "Add field")
    assert "already" in window.banner.text()


def test_vault_search_filter_and_clear(qtbot, app, window, cats):
    app.ideas.create(title="Crop scanner", category_ids=[cats["Agriculture"]], tags=["mobile"])
    other = app.ideas.create(title="Essay marker", category_ids=[cats["Education"]])
    app.ideas.set_status(other.id, IdeaStatus.PLANNED)
    gone = app.ideas.create(title="Bad one")
    app.ideas.dismiss(gone.id)
    window.show_page("vault")
    vault = window.vault
    names = lambda: [app.repo.get_idea(c.idea_id).title for c in cards(vault)]
    qtbot.waitUntil(lambda: sorted(names()) == ["Crop scanner", "Essay marker"])
    vault.search.setText("crop")
    qtbot.waitUntil(lambda: names() == ["Crop scanner"])
    vault.clear_filters()
    vault.status.setCurrentIndex(vault.status.findData("planned"))
    qtbot.waitUntil(lambda: names() == ["Essay marker"])
    vault.clear_filters()
    vault.tag.setCurrentIndex(vault.tag.findData("mobile"))
    qtbot.waitUntil(lambda: names() == ["Crop scanner"])
    vault.clear_filters()
    vault.status.setCurrentIndex(vault.status.findData("dismissed"))
    qtbot.waitUntil(lambda: names() == ["Bad one"])
    press(qtbot, cards(vault)[0], "Bring back")
    qtbot.waitUntil(lambda: names() == [])
    qtbot.waitUntil(lambda: "No ideas match" in texts(vault))
    vault.clear_filters()
    qtbot.waitUntil(lambda: len(names()) == 3)


def test_idea_page_evaluate_research_status_and_notes(qtbot, app, window, tmp_path):
    idea = app.ideas.create(title="Pump log", problem="<b>Farmers</b> argue")
    window.show_page("vault")
    window.open_idea(idea.id)
    detail = window.detail
    assert "<b>Farmers</b> argue" in texts(detail)  # shown as text, not markup
    press(qtbot, detail, "Evaluate")
    idle(qtbot, app)
    press(qtbot, detail, "Research")
    idle(qtbot, app)
    shown = texts(detail)
    for expected in ("Evidence against", "Hypotheses", "Yes, something close already exists", "Worth a closer look"):
        assert expected in shown, expected
    assert detail.tabs.tabText(3) == "Sources (2)"
    assert detail.research.text() == "Research again"
    detail.status.setCurrentIndex(detail.status.findData("building"))
    assert app.repo.get_idea(idea.id).status == "building"

    detail.notes.setPlainText("Ask the cooperative")
    press(qtbot, detail, "← Back")
    assert window.current() == "vault"
    again = Repository(app.repo.path)
    assert again.find_ideas()[0].notes == "Ask the cooperative"
    again.close()


def test_notes_survive_refresh_and_close(qtbot, app, window):
    idea = app.ideas.create(title="Pump log")
    window.open_idea(idea.id)
    window.detail.notes.setPlainText("half a thought")
    app.ideas.edit(idea.id, tags=["x"])  # a background change redraws the page
    qtbot.wait(200)
    assert window.detail.notes.toPlainText() == "half a thought"
    window.close()
    assert app.repo.get_idea(idea.id).notes == "half a thought"


def test_notes_do_not_leak_between_ideas(qtbot, app, window):
    a, b = app.ideas.create(title="A"), app.ideas.create(title="B")
    window.open_idea(a.id)
    window.detail.notes.setPlainText("for A")
    window.open_idea(b.id)
    qtbot.wait(700)
    assert app.repo.get_idea(a.id).notes == "for A" and app.repo.get_idea(b.id).notes == ""
    assert window.detail.notes.toPlainText() == ""


def test_delete_asks_first(qtbot, app, window, monkeypatch):
    idea = app.ideas.create(title="Pump log")
    window.show_page("vault")
    window.open_idea(idea.id)
    monkeypatch.setattr(idea_detail, "confirm", lambda *a: False)
    press(qtbot, window.detail, "Delete")
    assert app.repo.get_idea(idea.id)
    monkeypatch.setattr(idea_detail, "confirm", lambda *a: True)
    press(qtbot, window.detail, "Delete")
    assert app.repo.get_idea(idea.id) is None and window.current() == "vault"
    qtbot.wait(150)
    assert cards(window.vault) == []


def test_export(qtbot, app, window, monkeypatch, tmp_path):
    idea = app.ideas.create(title="Pump/log: v1")
    window.open_idea(idea.id)
    target = tmp_path / "out.md"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    press(qtbot, window.detail, "Export")
    assert target.read_text().startswith("# Pump/log: v1")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "no" / "out.md"), ""))
    press(qtbot, window.detail, "Export")
    assert "couldn't be written" in window.banner.text()


def test_idea_dialog(qtbot, app, window, cats):
    dialog = IdeaDialog(window, app)
    dialog.ok.click()
    assert dialog.error.text() == "Give the idea a title." and dialog.idea_id is None
    dialog.title.setText("My idea")
    dialog.tags.setText("one, two")
    dialog.categories.select([cats["Education"]])
    dialog.ok.click()
    idea = app.repo.get_idea(dialog.idea_id)
    assert idea.saved and [t.name for t in idea.tags] == ["one", "two"]
    edit = IdeaDialog(window, app, idea)
    edit.problem.setPlainText("New problem")
    edit.ok.click()
    assert app.repo.get_idea(idea.id).problem == "New problem"


def test_schedule_page(qtbot, app, window, cats, monkeypatch):
    dialog = ScheduleDialog(window, app)
    dialog.show()
    dialog.ok.click()
    assert "category" in dialog.error.text()
    dialog.categories.select([cats["Education"]])
    dialog.frequency.setCurrentIndex(1)
    assert not dialog.day_row.isHidden() and dialog.hours.isHidden()
    for box in dialog.days:
        box.setChecked(False)
    dialog.ok.click()
    assert "day of the week" in dialog.error.text()
    dialog.days[2].setChecked(True)
    dialog.ok.click()
    window.show_page("schedule")
    page = window.schedule
    assert "Wed at 09:00" in texts(page) and "Last success: Never" in texts(page)
    press(qtbot, page, "Run now")
    idle(qtbot, app)
    assert "Last success: Today" in texts(page)
    assert app.repo.count_ideas(IdeaFilter(saved=False)) == 4
    monkeypatch.setattr("ideaforge.ui.schedule.confirm", lambda *a: True)
    press(qtbot, page, "Delete")
    qtbot.wait(200)
    assert "Nothing is scheduled yet." in texts(page)


def test_research_page(qtbot, app, window, monkeypatch):
    window.show_page("research")
    page = window.research
    press(qtbot, page, "Search")
    assert "Describe" in window.banner.text()
    page.query.setText("village pump log")
    press(qtbot, page, "Search")
    idle(qtbot, app)
    assert "2 results" in texts(page) and "Not searched: GitHub: no answer" in texts(page)
    app.settings.open_links_inside = False
    opened = []
    monkeypatch.setattr(widgets.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    press(qtbot, page, "PumpLog")
    assert opened == ["https://pumplog.example/"]
    widgets.open_url("file:///etc/passwd")
    assert len(opened) == 1


def test_settings(qtbot, app, window, monkeypatch, tmp_path):
    window.show_page("settings")
    page = window.settings
    qtbot.waitUntil(lambda: page.state.text() == "Ready")
    page.url.setText("nonsense")
    page.url.editingFinished.emit()
    assert "must start with http" in window.banner.text()
    assert app.repo.load_settings().ollama_url == "http://localhost:11434"
    page.timeout.setValue(120)
    assert app.repo.load_settings().request_timeout == 120
    page.provider.setCurrentIndex(page.provider.findData("openrouter"))
    assert not page.key_row.isHidden() and page.url.isHidden()
    page.key.setText("secret-key")
    press(qtbot, page, "Save key")
    assert app.secrets.get("openrouter_api_key") == "secret-key" and page.key.text() == ""
    assert b"secret-key" not in b"".join(p.read_bytes() for p in app.repo.path.parent.iterdir())
    press(qtbot, page, "Remove key")
    assert app.secrets.get("openrouter_api_key") is None
    target = tmp_path / "backup.db"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    press(qtbot, page, "Back up now")
    assert target.stat().st_size > 0


def test_settings_for_claude(qtbot, app, window):
    window.show_page("settings")
    page = window.settings
    page.provider.setCurrentIndex(page.provider.findData("claude"))
    assert not page.key_row.isHidden() and page.account.isHidden() and page.autostart.isHidden()
    assert page.model.currentText() == "claude-opus-5-6" and "Console account pays" in page.privacy.text()
    page.key.setText("sk-test")
    press(qtbot, page, "Save key")
    assert app.secrets.get("anthropic_api_key") == "sk-test" and app.secrets.get("openrouter_api_key") is None
    page.provider.setCurrentIndex(page.provider.findData("claude_code"))
    assert page.key_row.isHidden() and not page.account.isHidden()
    assert page.model.currentText() == "Automatic" and "plan's usage limits" in page.privacy.text()
    page.model.setCurrentText("sonnet")
    page._model_chosen()
    assert app.repo.load_settings().claude_code_model == "sonnet"


def test_shortcuts_dashboard_and_resizing(qtbot, app, window, cats):
    app.discovery.discover(JobContext(), DiscoveryMode.BUILD, [cats["Education"]], 7)
    qtbot.wait(250)
    assert "See all 7 suggestions" in [b.text() for b in window.dashboard.findChildren(QPushButton)]
    idea = app.ideas.create(title="A rather long title for an idea " * 5, problem="word " * 80)
    for size in ((720, 480), (1900, 1000), (1000, 700)):
        window.resize(*size)
        window.open_idea(idea.id)
        for name in ("detail", *window.pages):
            if name != "detail":
                window.show_page(name)
            qtbot.wait(20)
            page = window.pages[name]
            if name == "browser":
                continue  # websites scroll by themselves
            assert page.widget().width() <= page.viewport().width(), (name, size)
    window.activateWindow()
    qtbot.keyClick(window, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    assert window.current() == "vault"


def test_dialog_confirm_defaults_to_cancel(qtbot, window, monkeypatch):
    monkeypatch.setattr(dialogs.QMessageBox, "exec", lambda self: 0)
    assert dialogs.confirm(window, "Delete", "Sure?", "Delete") is False


def test_scrolling_does_not_change_settings(qtbot, window):
    window.show_page("settings")
    field = window.settings.timeout
    window.setFocus()
    before = field.value()

    def scroll():
        center = QPointF(field.rect().center())
        QApplication.sendEvent(field, QWheelEvent(
            center, field.mapToGlobal(center), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    scroll()
    assert field.value() == before
    window.activateWindow()
    field.setFocus()
    qtbot.waitUntil(field.hasFocus)
    scroll()
    assert field.value() > before
