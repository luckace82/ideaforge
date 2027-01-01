"""Everything a person does with ideas by hand, plus duplicate and related-idea lookup."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from ..core.config import Settings
from ..core.events import CATEGORIES_CHANGED, IDEAS_CHANGED, EventBus
from ..core.schemas import EvaluationDraft, IdeaStatus, verdict
from ..database.models import Idea, IdeaMemory
from ..database.repository import Repository, idea_text
from ..providers.base import AIProvider
from . import similarity


@dataclass(frozen=True)
class Embedded:
    model: str = ""
    vector: bytes | None = None


class IdeaService:
    def __init__(self, repo: Repository, bus: EventBus, provider: Callable[[], AIProvider],
                 settings: Callable[[], Settings]) -> None:
        self._repo, self._bus, self._provider, self._settings = repo, bus, provider, settings

    def _changed(self, idea_id: int | None = None) -> None:
        self._bus.emit(IDEAS_CHANGED, idea_id)

    # ---- managing ----

    def create(self, **fields: Any) -> Idea:
        """Add the user's own idea straight to the vault."""
        tags = fields.pop("tags", ())
        idea = self._repo.add_idea(saved=True, **fields)
        if tags:
            self._repo.set_idea_labels(idea.id, tags=tags)
        self._changed(idea.id)
        return idea

    def edit(self, idea_id: int, *, tags: Iterable[str] | None = None,
             category_ids: Iterable[int] | None = None, **fields: Any) -> None:
        if fields:
            self._repo.update_idea(idea_id, **fields)
        if tags is not None or category_ids is not None:
            self._repo.set_idea_labels(idea_id, tags=tags, category_ids=category_ids)
        self._changed(idea_id)

    def save(self, idea_id: int) -> None:
        self._repo.update_idea(idea_id, saved=True, dismissed=False)
        self._changed(idea_id)

    def dismiss(self, idea_id: int) -> None:
        """Hide a suggestion. It is remembered so it won't be suggested again."""
        self._repo.update_idea(idea_id, dismissed=True, saved=False)
        self._changed(idea_id)

    def undo_dismiss(self, idea_id: int) -> None:
        self._repo.update_idea(idea_id, dismissed=False)
        self._changed(idea_id)

    def set_status(self, idea_id: int, status: IdeaStatus) -> None:
        self._repo.update_idea(idea_id, status=str(status), saved=True, dismissed=False)
        self._changed(idea_id)

    def set_notes(self, idea_id: int, notes: str) -> None:
        self._repo.update_idea(idea_id, notes=notes)  # no event: would redraw while typing

    def delete(self, idea_id: int) -> None:
        self._repo.delete_idea(idea_id)
        self._changed()

    def add_category(self, name: str) -> Any:
        category = self._repo.add_category(name)
        self._bus.emit(CATEGORIES_CHANGED)
        return category

    def delete_category(self, category_id: int) -> None:
        self._repo.delete_category(category_id)
        self._bus.emit(CATEGORIES_CHANGED)
        self._changed()

    def set_favorites(self, category_ids: Iterable[int]) -> None:
        self._repo.set_favorites(category_ids)
        self._bus.emit(CATEGORIES_CHANGED)

    # ---- similarity ----

    def embed(self, texts: list[str]) -> list[Embedded]:
        reply = self._provider().embed(texts) if texts else None
        if reply is None:
            return [Embedded() for _ in texts]
        model, vectors = reply
        return [Embedded(model, similarity.pack(v)) for v in vectors]

    def load_memory(self) -> list[IdeaMemory]:
        """Past ideas, with any missing embeddings filled in when a model is available."""
        memories = self._repo.memories()
        if not memories:
            return []
        probe = self.embed([memories[0].text])[0]
        if probe.vector is None:
            return memories
        stale = [m for m in memories if m.embed_model != probe.model]
        vectors = {}
        for memory, item in zip(stale, self.embed([m.text for m in stale])):
            if item.vector:
                memory.embedding, memory.embed_model = item.vector, item.model
                vectors[memory.id] = item.vector
        if vectors:
            self._repo.set_embeddings(vectors, probe.model)
        return memories

    def find_duplicate(self, title: str, text: str, item: Embedded,
                       memories: Iterable[IdeaMemory]) -> IdeaMemory | None:
        threshold = self._settings().similarity_threshold
        for memory in memories:
            if similarity.same_title(title, memory.title):
                return memory
            if item.vector and memory.embedding and item.model == memory.embed_model:
                if similarity.cosine(item.vector, memory.embedding) >= threshold:
                    return memory
            elif similarity.lexical(text, memory.text) >= similarity.LEXICAL_THRESHOLD:
                return memory
        return None

    def related(self, idea_id: int, limit: int = 4) -> list[tuple[Idea, float]]:
        """Closest other ideas. Uses stored vectors only, so it is instant and works offline."""
        memories = self._repo.memories()
        own = next((m for m in memories if m.idea_id == idea_id), None)
        if own is None:
            return []
        scored: list[tuple[float, int]] = []
        for memory in memories:
            if memory.idea_id in (None, idea_id):
                continue
            if own.embedding and memory.embedding and own.embed_model == memory.embed_model:
                score, minimum = similarity.cosine(own.embedding, memory.embedding), 0.62
            else:
                score, minimum = similarity.lexical(own.text, memory.text), 0.15
            if score >= minimum:
                scored.append((score, memory.idea_id))  # type: ignore[arg-type]
        found: list[tuple[Idea, float]] = []
        for score, other_id in sorted(scored, reverse=True):
            other = self._repo.get_idea(other_id)
            if other and not other.dismissed:
                found.append((other, score))
            if len(found) == limit:
                break
        return found

    # ---- export ----

    def to_markdown(self, idea_id: int) -> str:
        idea = self._repo.get_idea(idea_id)
        if idea is None:
            return ""
        lines = [f"# {idea.title}", ""]
        facts = [f"Status: {idea.status if idea.saved else 'suggestion, not saved'}"]
        if idea.categories:
            facts.append("Categories: " + ", ".join(c.name for c in idea.categories))
        if idea.tags:
            facts.append("Tags: " + ", ".join(t.name for t in idea.tags))
        lines += [*(f"- {f}" for f in facts), ""]
        for heading, text in (("Problem", idea.problem), ("Proposed solution", idea.solution),
                              ("Target audience", idea.audience)):
            if text:
                lines += [f"## {heading}", "", text, ""]
        if idea.evaluation:
            e = EvaluationDraft.model_validate(idea.evaluation)
            lines += [
                "## Evaluation", "",
                f"AI estimate: {idea.score}/100. {verdict(idea.score or 0)}.", "",
                f"- Novelty {e.novelty_score}/5: {e.novelty_assessment}",
                f"- Feasibility {e.feasibility_score}/5: {e.technical_feasibility}",
                f"- Difficulty {e.difficulty_score}/5: {e.development_difficulty}",
                f"- Impact {e.impact_score}/5: {e.potential_impact}",
                f"- Monetization {e.monetization_score}/5: {e.monetization}",
                f"- Biggest risk: {e.biggest_risk}",
                f"- Existing alternatives: {', '.join(e.existing_alternatives) or 'none named'}",
                f"- Suggested stack: {', '.join(e.tech_stack)}", ""]
        if idea.findings:
            lines += ["## Research", ""]
            if idea.research and idea.research.get("explanation"):
                lines += [f"AI summary: {idea.research['explanation']}", ""]
            for heading, rows in (
                ("Verified findings", [f for f in idea.findings if f.kind == "verified" and not f.against]),
                ("Evidence against", [f for f in idea.findings if f.kind == "verified" and f.against]),
                ("AI hypotheses (unverified)", [f for f in idea.findings if f.kind != "verified"])):
                if rows:
                    lines += [f"### {heading}", ""]
                    for f in rows:
                        cite = f" ([source]({f.source.url}))" if f.source else ""
                        quote = f" “{f.quote}”" if f.quote else ""
                        lines.append(f"- {f.text}{quote}{cite}")
                    lines.append("")
        sources = [s for s in idea.sources if s.relation != "unrelated"]
        if sources:
            lines += ["## Sources", ""]
            for s in sources:
                detail = ", ".join(x for x in (s.provider, str(s.published or ""), s.metric) if x)
                lines.append(f"- [{s.title.replace('[', '(').replace(']', ')')}]({s.url}) ({detail})")
            lines.append("")
        if idea.notes:
            lines += ["## Notes", "", idea.notes, ""]
        return "\n".join(lines)


def text_of(idea: Idea) -> str:
    return idea_text(idea.title, idea.problem, idea.solution)
