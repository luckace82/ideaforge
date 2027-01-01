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
from ..providers.openrouter import KEY_NAME
from .dialogs import confirm
from .widgets import Card, Page, button, clear, heading, in_background, label, row, set_role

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
        self.provider.addItem("Ollama, on this computer", "ollama")
        self.provider.addItem("OpenRouter, in the cloud", "openrouter")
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
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.activated.connect(self._model_chosen)
        self.model.lineEdit().editingFinished.connect(self._model_chosen)
        form.addRow("Model", self.model)
        self.autostart = self._check("Start and stop Ollama automatically", "autostart_ollama")
        form.addRow("", self.autostart)
        self.timeout = self._number(QSpinBox(), "request_timeout", 10, 3600, " seconds")
        form.addRow("Time limit per answer", self.timeout)
        self.privacy = label(
            "With OpenRouter, your ideas are sent to the cloud and your OpenRouter account pays for usage.", "small")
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

    def _show_provider(self) -> None:
        cloud = self.provider.currentData() == "openrouter"
        form = self.url.parentWidget().layout().itemAt(1).layout()
        assert isinstance(form, QFormLayout)
        form.setRowVisible(self.url, not cloud)
        form.setRowVisible(self.autostart, not cloud)
        form.setRowVisible(self.key_row, cloud)
        self.privacy.setVisible(cloud)
        if cloud:
            stored = bool(self._app.secrets.get(KEY_NAME))
            self.key.setPlaceholderText("A key is stored. Enter a new one to replace it." if stored else "Paste your key")
        self._fill_models([])

    def _fill_models(self, models: list[str]) -> None:
        cloud = self.provider.currentData() == "openrouter"
        current = self._app.settings.openrouter_model if cloud else self._app.settings.ollama_model
        self.model.blockSignals(True)
        self.model.clear()
        if not cloud:
            self.model.addItem("Automatic")
        self.model.addItems(models)
        self.model.setCurrentText(current or ("" if cloud else "Automatic"))
        self.model.blockSignals(False)
        self.model.lineEdit().setPlaceholderText("Check the connection to see the models")

    def _model_chosen(self, *_: object) -> None:
        name = self.model.currentText().strip()
        cloud = self.provider.currentData() == "openrouter"
        changed = self._change(openrouter_model=name) if cloud else self._change(
            ollama_model="" if name == "Automatic" else name)
        if changed:
            self.check_ai()

    def _save_key(self) -> None:
        key = self.key.text().strip()
        if not key:
            self.message.emit("Paste your API key first.", "error")
            return
        if self._app.secrets.set(KEY_NAME, key):
            self.message.emit("The key was saved in your system keyring.", "success")
        else:
            self.message.emit("No secure keyring is available, so the key is kept only until IdeaForge closes.", "info")
        self.key.clear()
        self._show_provider()
        self.check_ai()

    def _remove_key(self) -> None:
        self._app.secrets.delete(KEY_NAME)
        self.key.clear()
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
