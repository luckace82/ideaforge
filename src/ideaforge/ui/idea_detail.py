"""Everything about one idea."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFileDialog, QLabel, QPlainTextEdit, QSizePolicy, QTabWidget, QVBoxLayout, QWidget

from ..context import AppContext
from ..core.schemas import EvaluationDraft, IdeaStatus, verdict
from ..database.models import Finding, Idea, Source
from .dialogs import IdeaDialog, confirm
from .widgets import (
    STATUS_LABELS, Card, IdeaCard, Page, RatingBar, button, clear, label, open_url, row, when, wrapping_row)

QUOTE_NOTE = "Each quote was found word for word in its source. What it means for your idea is the AI's view."
EXISTS = {
    "yes": "Yes, something close already exists", "partly": "Partly: there is overlap",
    "not_found": "Nothing close was found", "unknown": "Not checked by AI yet"}
RELATION_LABELS = {
    "competitor": "Competitors", "similar": "Similar work", "inspiration": "What inspired this idea",
    "background": "Background", "unreviewed": "Not reviewed by AI", "unrelated": "Probably unrelated"}


class IdeaDetailPage(Page):
    back = Signal()
    open_idea = Signal(int)
    message = Signal(str, str)

    def __init__(self, app: AppContext) -> None:
        super().__init__()
        self._app = app
        self.idea: Idea | None = None
        self.body.addLayout(row(button("← Back", self._leave, "link"), 1))
        self._title = label("", "title", selectable=True)
        self.body.addWidget(self._title)
        self._facts = label("", "small")
        self.body.addWidget(self._facts)

        self.status = QComboBox()
        self.status.setAccessibleName("Status")
        for value, text in STATUS_LABELS.items():
            self.status.addItem(text, str(value))
        self.status.currentIndexChanged.connect(self._set_status)
        self.save = button("Save to vault", lambda: self._app.ideas.save(self._id()), "primary")
        self.evaluate = button("Evaluate", lambda: self._start(self._app.start_evaluation))
        self.research = button("Research", lambda: self._start(self._app.start_research))
        self.delete = button("Delete", self._delete, "danger")
        self.body.addWidget(wrapping_row(
            self.save, self.status, self.evaluate, self.research,
            button("Edit", self._edit), button("Export", self._export), self.delete))

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self._panes: dict[str, QVBoxLayout] = {}
        for name in ("Overview", "Evaluation", "Research", "Sources"):
            pane = QWidget()
            layout = QVBoxLayout(pane)
            layout.setContentsMargins(0, 14, 0, 0)
            layout.setSpacing(12)
            self._panes[name] = layout
            self.tabs.addTab(pane, name)
        notes = QWidget()
        layout = QVBoxLayout(notes)
        layout.setContentsMargins(0, 14, 0, 0)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Plans, questions, people to ask, decisions…")
        self.notes.setMinimumHeight(340)
        self._notes_state: QLabel = label("Notes are saved as you type.", "small")
        layout.addWidget(self.notes)
        layout.addWidget(self._notes_state)
        self.tabs.addTab(notes, "Notes")
        self.tabs.currentChanged.connect(self._fit_tab)
        self._fit_tab()
        self.body.addWidget(self.tabs)

        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(600)
        self._notes_timer.timeout.connect(self.save_notes)
        self.notes.textChanged.connect(self._notes_edited)

    def _fit_tab(self, *_: object) -> None:
        """Size the page to the open tab, not to the tallest one."""
        for index in range(self.tabs.count()):
            fit = QSizePolicy.Policy.Preferred if index == self.tabs.currentIndex() else QSizePolicy.Policy.Ignored
            self.tabs.widget(index).setSizePolicy(QSizePolicy.Policy.Preferred, fit)
        self.tabs.updateGeometry()

    # ---- state ----

    def _id(self) -> int:
        assert self.idea is not None
        return self.idea.id

    def show_idea(self, idea_id: int) -> None:
        self.save_notes()
        changed = self.idea is None or self.idea.id != idea_id
        self.idea = self._app.repo.get_idea(idea_id)
        if changed and self.idea:
            with QSignalBlocker(self.notes):
                self.notes.setPlainText(self.idea.notes)
            self._notes_state.setText("Notes are saved as you type.")
            self.tabs.setCurrentIndex(0)
            self.verticalScrollBar().setValue(0)
        self.refresh()

    def _notes_edited(self) -> None:
        self._notes_state.setText("Saving…")
        self._notes_timer.start()

    def save_notes(self) -> None:
        """Write pending notes now. Also called when leaving the page or closing the app."""
        if self._notes_timer.isActive() or self._notes_state.text() == "Saving…":
            self._notes_timer.stop()
            if self.idea:
                self._app.ideas.set_notes(self.idea.id, self.notes.toPlainText())
                self._notes_state.setText("Saved.")

    def update_busy(self) -> None:
        if not self.idea:
            return
        for widget, key, idle, busy, done in (
            (self.evaluate, "evaluate", "Evaluate", "Evaluating…", bool(self.idea.evaluation)),
            (self.research, "research", "Research", "Researching…", bool(self.idea.researched_at))):
            running = self._app.jobs.is_active(f"{key}:{self.idea.id}")
            widget.setEnabled(not running)
            widget.setText(busy if running else f"{idle} again" if done else idle)

    def refresh(self) -> None:
        if self.idea is None:
            return
        fresh = self._app.repo.get_idea(self.idea.id)
        if fresh is None:
            self.idea = None
            self.back.emit()
            return
        self.idea = idea = fresh
        self._title.setText(idea.title)
        facts = [c.name for c in idea.categories] + [f"#{t.name}" for t in idea.tags]
        self._facts.setText("  ·  ".join([*facts, f"Added {when(idea.created_at).replace('Today', 'today').replace('Yesterday', 'yesterday')}"]))
        self.save.setVisible(not idea.saved)
        self.status.setVisible(idea.saved)
        with QSignalBlocker(self.status):
            self.status.setCurrentIndex(self.status.findData(idea.status))
        self.update_busy()
        for layout in self._panes.values():
            clear(layout)
        self._overview(self._panes["Overview"], idea)
        self._evaluation(self._panes["Evaluation"], idea)
        self._research(self._panes["Research"], idea)
        self._sources(self._panes["Sources"], idea)
        for layout in self._panes.values():
            layout.addStretch(1)
        shown = [s for s in idea.sources if s.relation != "unrelated"]
        self.tabs.setTabText(3, f"Sources ({len(shown)})" if shown else "Sources")

    # ---- actions ----

    def _leave(self) -> None:
        self.save_notes()
        self.back.emit()

    def _start(self, start: object) -> None:
        start(self._id())  # type: ignore[operator]
        self.update_busy()

    def _set_status(self) -> None:
        if self.idea:
            self._app.ideas.set_status(self.idea.id, IdeaStatus(self.status.currentData()))

    def _edit(self) -> None:
        IdeaDialog(self, self._app, self._app.repo.get_idea(self._id())).exec()

    def _export(self) -> None:
        idea = self.idea
        assert idea is not None
        self.save_notes()
        name = "".join(c if c.isalnum() or c in " -_" else "" for c in idea.title).strip()[:80] or "idea"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export idea", str(Path.home() / f"{name}.md"), "Markdown (*.md)")
        if path:
            try:
                Path(path).write_text(self._app.ideas.to_markdown(idea.id), encoding="utf-8")
                self.message.emit(f"Exported to {path}", "success")
            except OSError as exc:
                self.message.emit(f"The file couldn't be written: {exc.strerror}", "error")

    def _delete(self) -> None:
        assert self.idea is not None
        if confirm(self, "Delete idea", f"Delete “{self.idea.title}” with its research and notes? "
                   "This can't be undone.", "Delete"):
            idea_id = self.idea.id
            self._notes_timer.stop()
            self._notes_state.setText("")
            self.idea = None
            self._app.ideas.delete(idea_id)
            self.back.emit()
            self.message.emit("Idea deleted.", "info")

    # ---- tabs ----

    def _overview(self, layout: QVBoxLayout, idea: Idea) -> None:
        for heading, text in (("Problem", idea.problem), ("Proposed solution", idea.solution),
                              ("Target audience", idea.audience)):
            card = Card(heading)
            card.body.addWidget(label(text, selectable=True) if text
                                else label("Nothing written yet. Choose Edit to add it.", "muted"))
            layout.addWidget(card)
        related = self._app.ideas.related(idea.id)
        if related:
            layout.addWidget(label("Related ideas", "section"))
            for other, _ in related:
                card = IdeaCard(other, compact=True)
                card.opened.connect(self.open_idea)
                layout.addWidget(card)

    def _evaluation(self, layout: QVBoxLayout, idea: Idea) -> None:
        if not idea.evaluation:
            layout.addWidget(label("Not evaluated yet. Choose Evaluate to rate this idea.", "muted"))
            return
        e = EvaluationDraft.model_validate(idea.evaluation)
        top = Card()
        summary = QVBoxLayout()
        summary.setSpacing(2)
        summary.addWidget(label(verdict(idea.score or 0), "section"))
        summary.addWidget(label(
            "AI estimate that takes the research into account." if idea.evaluated_with_sources else
            "AI estimate from general knowledge only. Choose Research to check it against real sources.", "small"))
        line = row(label(str(idea.score), "bigscore", wrap=False), spacing=16)
        line.addLayout(summary, 1)
        top.body.addLayout(line)
        layout.addWidget(top)
        ratings = Card()
        ratings.body.setSpacing(12)
        for name, value, text in (
            ("Novelty", e.novelty_score, e.novelty_assessment),
            ("Technical feasibility", e.feasibility_score, e.technical_feasibility),
            ("Development difficulty", e.difficulty_score, e.development_difficulty),
            ("Potential impact", e.impact_score, e.potential_impact),
            ("Monetization", e.monetization_score, e.monetization)):
            heading = label(name, "name", wrap=False)
            heading.setMinimumWidth(190)
            ratings.body.addLayout(row(heading, RatingBar(value), label(f"{value}/5", "small", wrap=False), 1))
            ratings.body.addWidget(label(text, selectable=True))
        layout.addWidget(ratings)
        for heading, text in (
            ("Biggest risk", e.biggest_risk), ("Existing alternatives", ", ".join(e.existing_alternatives)),
            ("Suggested technology", ", ".join(e.tech_stack))):
            card = Card(heading)
            card.body.addWidget(label(text or "None named.", selectable=True))
            layout.addWidget(card)

    def _research(self, layout: QVBoxLayout, idea: Idea) -> None:
        if not idea.research:
            layout.addWidget(label(
                "Not researched yet. Choose Research to look for products, open-source projects, papers and "
                "discussions. The search words are sent to public search services.", "muted"))
            return
        info = idea.research
        top = Card("Does this already exist?")
        top.body.addWidget(label(EXISTS[info.get("already_exists", "unknown")], "name"))
        if info.get("explanation"):
            top.body.addWidget(label(info["explanation"], selectable=True))
            top.body.addWidget(label(f"AI's reading of the sources. Researched: {when(idea.researched_at)}.", "small"))
        if info.get("ai_problem"):
            top.body.addWidget(label(
                f"The sources were saved, but the AI couldn't review them. {info['ai_problem']}", "bad"))
        if info.get("problems"):
            top.body.addWidget(label("Not searched: " + "; ".join(info["problems"]), "small"))
        layout.addWidget(top)
        verified = [f for f in idea.findings if f.kind == "verified"]
        groups = (
            ("Evidence against", QUOTE_NOTE, [f for f in verified if f.against]),
            ("Verified findings", QUOTE_NOTE,
             [f for f in verified if not f.against]),
            ("Hypotheses", "Written by AI and not backed by a source. Check these yourself.",
             [f for f in idea.findings if f.kind != "verified"]))
        for heading, note, rows in groups:
            if rows:
                layout.addWidget(self._findings(heading, note, rows))

    def _findings(self, heading: str, note: str, rows: list[Finding]) -> Card:
        card = Card(heading)
        if note:
            card.body.addWidget(label(note, "small"))
        for finding in rows:
            card.body.addWidget(label(finding.text, selectable=True))
            if finding.source:
                card.body.addWidget(label(f"“{finding.quote}”", "muted", selectable=True))
                url = finding.source.url
                link = button(finding.source.title[:70], lambda u=url: open_url(u), "link")
                link.setToolTip(url)
                card.body.addLayout(row(link, 1))
        return card

    def _sources(self, layout: QVBoxLayout, idea: Idea) -> None:
        if not idea.sources:
            layout.addWidget(label("No sources yet. Choose Research to find some.", "muted"))
        for relation, heading in RELATION_LABELS.items():
            rows = [s for s in idea.sources if s.relation == relation]
            if rows:
                card = Card(heading)
                for source in rows:
                    add_source(card, source)
                layout.addWidget(card)


def add_source(card: Card, source: Source | object) -> None:
    """Show a stored Source or a fresh SearchResult."""
    url = source.url  # type: ignore[attr-defined]
    title = button(source.title[:95], lambda: open_url(url), "title")  # type: ignore[attr-defined]
    title.setToolTip(url)
    policy = title.sizePolicy()
    policy.setHorizontalPolicy(policy.Policy.Ignored)
    title.setSizePolicy(policy)
    line = row(title)
    line.setStretch(0, 1)
    card.body.addLayout(line)
    published = source.published  # type: ignore[attr-defined]
    facts = [source.provider, f"{published:%-d %b %Y}" if published else "", source.metric]  # type: ignore[attr-defined]
    card.body.addWidget(label("  ·  ".join(f for f in facts if f), "small"))
    if source.snippet:  # type: ignore[attr-defined]
        card.body.addWidget(label(source.snippet[:260], "muted"))  # type: ignore[attr-defined]
