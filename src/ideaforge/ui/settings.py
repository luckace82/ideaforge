"""Settings. Every change is saved as soon as it is made."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget)

from ..context import AppContext
from ..core.jobs import UserFacingError
from ..providers.base import ProviderStatus
from ..providers import claude, claude_code, openrouter
from .dialogs import confirm
from .widgets import Card, Page, button, clear, heading, in_background, label, row, set_role

# provider: (label, key name or "", setting that holds the model, note)
PROVIDERS = {
    "ollama": ("Ollama, on this computer", "", "ollama_model", ""),
    "claude": ("Claude API, in the cloud", claude.KEY_NAME, "claude_model",
               "Your ideas are sent to Anthropic, and your Claude Console account pays for each answer."),
    "claude_code": ("Claude Code, with your Claude plan", "", "claude_code_model",
                    "Your ideas are sent to Anthropic. Answers count towards your plan's usage limits, shared with "
                    "your coding. For your own use only."),
    "openrouter": ("OpenRouter, in the cloud", openrouter.KEY_NAME, "openrouter_model",
                   "Your ideas are sent to OpenRouter and the model's maker, and your OpenRouter account pays for usage."),
}
HAS_AUTOMATIC = ("ollama", "claude_code")

SEARCH_SERVICES = [
    ("search_web", "Web pages and products (DuckDuckGo)"), ("search_github", "Open-source projects (GitHub)"),
    ("search_hackernews", "Discussions (Hacker News)"), ("search_arxiv", "Research papers (arXiv)"),
    ("search_crossref", "Journal articles (Crossref)")]


class SettingsPage(Page):
    message = Signal(str, str)

    def __init__(self, app: AppContext) -> None:
        super().__init__("Settings")
        self._app = app
        self._loading = True
        s = app.settings

        ai = Card("AI")
        form = self._form(ai)
        self.provider = QComboBox()
        for value, details in PROVIDERS.items():
            self.provider.addItem(details[0], value)
        self.provider.setCurrentIndex(self.provider.findData(s.ai_provider))
        self.provider.currentIndexChanged.connect(self._provider_changed)
        form.addRow("Provider", self.provider)
        self.url = QLineEdit(s.ollama_url)
        self.url.editingFinished.connect(lambda: self._change(ollama_url=self.url.text()))
        form.addRow("Ollama address", self.url)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_row = QWidget()
        key_line = row(self.key, button("Save key", self._save_key), button("Remove key", self._remove_key))
        key_line.setStretch(0, 1)
        self.key_row.setLayout(key_line)
        form.addRow("API key", self.key_row)
        self.account = QComboBox()
        self.account.addItem("Default", "")
        for folder in claude_code.accounts():
            if folder != str(Path.home() / ".claude"):
                self.account.addItem(folder.replace(str(Path.home()), "~", 1), folder)
        if s.claude_code_dir and self.account.findData(s.claude_code_dir) < 0:
            self.account.addItem(s.claude_code_dir, s.claude_code_dir)
        self.account.setCurrentIndex(self.account.findData(s.claude_code_dir))
        self.account.currentIndexChanged.connect(self._account_changed)
        form.addRow("Claude Code account", self.account)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setMinimumWidth(260)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.activated.connect(self._model_chosen)
        self.model.lineEdit().editingFinished.connect(self._model_chosen)
        form.addRow("Model", self.model)
        self.autostart = self._check("Start and stop Ollama automatically", "autostart_ollama")
        form.addRow("", self.autostart)
        self.timeout = self._number(QSpinBox(), "request_timeout", 10, 3600, " seconds")
        form.addRow("Time limit per answer", self.timeout)
        self.privacy = label("", "small")
        ai.body.addWidget(self.privacy)
        self.state = label("", "muted")
        line = row(self.state, button("Check connection", self.check_ai))
        line.setStretch(0, 1)
        ai.body.addLayout(line)
        self.body.addWidget(ai)

        finding = Card("Discovery")
        form = self._form(finding)
        form.addRow("Ideas per run", self._number(QSpinBox(), "ideas_per_run", 1, 12))
        threshold = self._number(QDoubleSpinBox(), "similarity_threshold", 0.5, 0.99)
        threshold.setSingleStep(0.01)
        threshold.setToolTip("Lower skips more ideas as repeats. 0.84 suits nomic-embed-text.")
        form.addRow("Count as a repeat above", threshold)
        form.addRow("", self._check("Evaluate every new idea straight away", "auto_evaluate"))
        form.addRow("", self._check("Look up recent research for New technology ideas", "use_signals"))
        self.body.addWidget(finding)

        searching = Card("Research sources")
        for name, text in SEARCH_SERVICES:
            searching.body.addWidget(self._check(text, name))
        searching.body.addWidget(self._check("Open links inside IdeaForge", "open_links_inside"))
        self.body.addWidget(searching)

        fields = Card("Your own categories")
        self._categories = QVBoxLayout()
        fields.body.addLayout(self._categories)
        self.body.addWidget(fields)

        data = Card("Data")
        data.body.addWidget(label("Your ideas are stored on this computer in:", "muted"))
        path = QLineEdit(str(app.repo.path))
        path.setReadOnly(True)
        path.setAccessibleName("Database location")
        data.body.addWidget(path)
        data.body.addLayout(row(
            button("Back up now", self._backup), button("Forget deleted ideas", self._forget), 1))
        data.body.addWidget(label(
            "IdeaForge remembers the text of deleted ideas so it won't suggest them again. "
            "Forgetting them erases that text.", "small"))
        self.body.addWidget(data)
        self._show_provider()
        self._loading = False

    # ---- helpers ----

    @staticmethod
    def _form(card: Card) -> QFormLayout:
        form = QFormLayout()
        form.setSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        card.body.addLayout(form)
        return form

    def _check(self, text: str, name: str) -> QCheckBox:
        box = QCheckBox(text)
        box.setChecked(getattr(self._app.settings, name))
        box.toggled.connect(lambda on: self._change(**{name: on}))
        return box

    def _number(self, box: Any, name: str, low: float, high: float, suffix: str = "") -> Any:
        box.setRange(low, high)
        box.setSuffix(suffix)
        box.setValue(getattr(self._app.settings, name))
        box.setKeyboardTracking(False)
        box.setMaximumWidth(160)
        box.valueChanged.connect(lambda value: self._change(**{name: value}))
        return box

    def _change(self, **changes: Any) -> bool:
        if self._loading or all(getattr(self._app.settings, k) == v for k, v in changes.items()):
            return False
        settings = self._app.settings.model_copy()
        try:
            for name, value in changes.items():
                setattr(settings, name, value)
        except ValueError as exc:
            detail = exc.errors()[0]["msg"] if hasattr(exc, "errors") else str(exc)
            self.message.emit(detail.removeprefix("Value error, "), "error")
            return False
        self._app.apply_settings(settings)
        return True

    # ---- AI ----

    def _provider_changed(self) -> None:
        self._change(ai_provider=self.provider.currentData())
        self._show_provider()
        self.check_ai()

    def _account_changed(self) -> None:
        self._change(claude_code_dir=self.account.currentData())
        self.check_ai()

    def _show_provider(self) -> None:
        kind = self.provider.currentData()
        _, key_name, _, note = PROVIDERS[kind]
        form = self.url.parentWidget().layout().itemAt(1).layout()
        assert isinstance(form, QFormLayout)
        form.setRowVisible(self.url, kind == "ollama")
        form.setRowVisible(self.autostart, kind == "ollama")
        form.setRowVisible(self.key_row, bool(key_name))
        form.setRowVisible(self.account, kind == "claude_code")
        self.privacy.setText(note)
        self.privacy.setVisible(bool(note))
        self.key.clear()
        if key_name:
            stored = bool(self._app.secrets.get(key_name))
            self.key.setPlaceholderText("A key is stored. Enter a new one to replace it." if stored else "Paste your key")
        self._fill_models([])

    def _fill_models(self, models: list[str]) -> None:
        kind = self.provider.currentData()
        automatic = kind in HAS_AUTOMATIC
        current = getattr(self._app.settings, PROVIDERS[kind][2])
        self.model.blockSignals(True)
        self.model.clear()
        if automatic:
            self.model.addItem("Automatic")
        self.model.addItems(models)
        self.model.setCurrentText(current or ("Automatic" if automatic else ""))
        self.model.blockSignals(False)
        self.model.lineEdit().setPlaceholderText("Check the connection to see the models")

    def _model_chosen(self, *_: object) -> None:
        name = self.model.currentText().strip()
        field = PROVIDERS[self.provider.currentData()][2]
        if self._change(**{field: "" if name == "Automatic" else name}):
            self.check_ai()

    def _save_key(self) -> None:
        key = self.key.text().strip()
        if not key:
            self.message.emit("Paste your API key first.", "error")
            return
        if self._app.secrets.set(PROVIDERS[self.provider.currentData()][1], key):
            self.message.emit("The key was saved in your system keyring.", "success")
        else:
            self.message.emit("No secure keyring is available, so the key is kept only until IdeaForge closes.", "info")
        self._app.reconnect()
        self._show_provider()
        self.check_ai()

    def _remove_key(self) -> None:
        self._app.secrets.delete(PROVIDERS[self.provider.currentData()][1])
        self._app.reconnect()
        self.message.emit("The key was removed.", "info")
        self._show_provider()
        self.check_ai()

    def check_ai(self) -> None:
        self.state.setText("Checking…")
        set_role(self.state, "role", "muted")
        in_background(self, self._app.provider.status, self._show_status)

    def _show_status(self, status: object) -> None:
        if not isinstance(status, ProviderStatus):
            status = ProviderStatus(False, "The connection couldn't be checked.")
        text = status.message
        if status.can_start and self._app.settings.autostart_ollama:
            text += " IdeaForge will start it when needed."
        self.state.setText(text)
        set_role(self.state, "role", "good" if status.ready else "muted" if status.can_start else "bad")
        if status.models:
            self._fill_models(status.models)

    # ---- categories and data ----

    def refresh(self) -> None:
        clear(self._categories)
        custom = [c for c in self._app.repo.categories() if c.custom]
        for category in custom:
            self._categories.addLayout(heading(
                label(category.name), button("Remove", lambda c=category: self._remove_category(c))))
        if not custom:
            self._categories.addWidget(label("None yet. Add one on the Discover page.", "muted"))

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self.check_ai()

    def _remove_category(self, category: Any) -> None:
        if confirm(self, "Remove category", f"Remove “{category.name}”? Ideas in it are kept.", "Remove"):
            self._app.ideas.delete_category(category.id)

    def _backup(self) -> None:
        name = str(Path.home() / f"ideaforge-backup-{date.today()}.db")
        path, _ = QFileDialog.getSaveFileName(self, "Back up your ideas", name, "Database (*.db)")
        if not path:
            return
        try:
            self._app.repo.backup(Path(path))
            self.message.emit(f"Backed up to {path}", "success")
        except UserFacingError as exc:
            self.message.emit(str(exc), "error")
        except Exception as exc:  # disk full, no permission, not a database
            self.message.emit(f"The backup failed: {exc}", "error")

    def _forget(self) -> None:
        if confirm(self, "Forget deleted ideas", "Erase the remembered text of deleted ideas? "
                   "They may be suggested again.", "Forget"):
            count = self._app.repo.forget_deleted()
            self.message.emit(f"Forgot {count} deleted idea{'' if count == 1 else 's'}.", "info")
