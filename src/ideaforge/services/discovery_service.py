"""Generates new ideas, skips repeats and stores the rest one by one."""
from __future__ import annotations

import logging
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ..core.config import Settings
from ..core.events import IDEAS_CHANGED, EventBus
from ..core.jobs import Cancelled, JobContext, UserFacingError
from ..core.schemas import DiscoveryMode, IdeaBatch, IdeaDraft, SearchResult
from ..database.models import Category
from ..database.repository import Repository, idea_text
from ..providers.base import AIProvider, ProviderError, ProviderUnavailable
from ..providers.search import SearchHub
from .catalog import LENSES, OPEN_CATEGORY, people_for, topic_for
from .evaluation_service import EvaluationService
from .idea_service import IdeaService

log = logging.getLogger(__name__)
BATCH = 2
RECENT_ANGLES = 40

SYSTEM = (
    "You find software and technology ideas for an independent developer. You are concrete: you name "
    "who has the problem, when it happens and what they do about it today. You write plain, short "
    "English. You never invent statistics, company names or quotes."
)
GOALS = {
    DiscoveryMode.BUILD: "Propose products one developer could build a first version of within three months.",
    DiscoveryMode.PROBLEMS: (
        "Focus on real problems that existing products handle badly. Make `problem` the strongest part: "
        "what happens, how often, and why current options fall short. Keep `solution` a first approach."),
    DiscoveryMode.EMERGING: (
        "Propose products that have only recently become practical because of newer technology or "
        "research. Name the technology in `solution` and say what it makes possible."),
    DiscoveryMode.CROSS: (
        "Take a method that is routine in {a} and use it to fix a problem in {b}. In `solution`, name "
        "the borrowed method and what has to change for it to work in {b}."),
}


@dataclass
class DiscoveryResult:
    run_id: int
    idea_ids: list[int] = field(default_factory=list)
    duplicates: int = 0
    warning: str = ""


class DiscoveryService:
    def __init__(self, repo: Repository, bus: EventBus, provider: Callable[[], AIProvider],
                 settings: Callable[[], Settings], ideas: IdeaService, evaluation: EvaluationService,
                 search: SearchHub, rng: random.Random | None = None) -> None:
        self._repo, self._bus, self._provider, self._settings = repo, bus, provider, settings
        self._ideas, self._evaluation, self._search = ideas, evaluation, search
        self._rng = rng or random.Random()

    def discover(self, ctx: JobContext, mode: DiscoveryMode, category_ids: Sequence[int],
                 count: int, schedule_id: int | None = None) -> DiscoveryResult:
        """Create up to `count` new ideas. Ideas already stored survive a later failure."""
        chosen = [c for c in self._repo.categories() if c.id in set(category_ids)]
        if not chosen:
            raise UserFacingError("Choose at least one category first.")
        provider = self._provider()
        provider.ensure_ready(ctx)

        result = DiscoveryResult(self._repo.start_run(str(mode), schedule_id))
        angles: list[str] = []
        error = ""
        try:
            self._generate(ctx, provider, mode, chosen, count, result, angles)
            if self._settings().auto_evaluate:
                self._evaluate(ctx, result)
        except Cancelled:
            error = "Stopped"
            raise
        except ProviderError as exc:
            error = str(exc)
            if not result.idea_ids:
                raise
            result.warning = error
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            self._repo.finish_run(result.run_id, created=len(result.idea_ids),
                                  duplicates=result.duplicates, angles=angles, error=error)
            self._bus.emit(IDEAS_CHANGED)
        if not result.idea_ids:
            raise UserFacingError(
                "Everything the AI came up with was too close to ideas you've already seen. "
                "Try other categories or another kind of discovery.")
        return result

    # ---- generating ----

    def _generate(self, ctx: JobContext, provider: AIProvider, mode: DiscoveryMode,
                  chosen: list[Category], count: int, result: DiscoveryResult, angles: list[str]) -> None:
        ctx.progress("Checking what you've already seen…")
        memories = self._ideas.load_memory()
        used = {a for run in self._repo.recent_runs(RECENT_ANGLES) for a in run.angles or []}
        signals: dict[int, list[SearchResult]] = {}
        order = self._rng.sample(chosen, len(chosen))
        attempts = (count + BATCH - 1) // BATCH + 3  # a few spare tries for repeats
        failures = 0
        for attempt in range(attempts):
            missing = count - len(result.idea_ids)
            if missing <= 0:
                break
            ctx.progress(f"Looking for ideas… {len(result.idea_ids)} of {count} found")
            target = order[attempt % len(order)]
            partner = self._partner(chosen, target) if mode is DiscoveryMode.CROSS else None
            headlines = self._headlines(ctx, mode, target, signals)
            prompt = self._prompt(mode, target, partner, headlines, used, angles,
                                  [m.title for m in memories[-12:]])
            try:
                batch = provider.generate(SYSTEM, prompt, IdeaBatch, ctx, temperature=0.9, max_tokens=1100)
            except ProviderUnavailable:
                raise
            except ProviderError:
                failures += 1
                if failures >= 2:
                    raise
                continue
            drafts = [d for d in batch.ideas if _usable(d)][:missing]
            texts = [idea_text(d.title, d.problem, d.solution) for d in drafts]
            for draft, text, item in zip(drafts, texts, self._ideas.embed(texts)):
                if self._ideas.find_duplicate(draft.title, text, item, memories):
                    result.duplicates += 1
                    continue
                inspiration = None
                if 1 <= draft.signal <= len(headlines):
                    inspiration = headlines[draft.signal - 1]
                idea = self._repo.add_idea(
                    title=draft.title, problem=draft.problem, solution=draft.solution,
                    audience=draft.audience, origin=str(mode), run_id=result.run_id,
                    category_ids=[c.id for c in (target, partner) if c],
                    embedding=item.vector, embed_model=item.model, inspiration=inspiration)
                result.idea_ids.append(idea.id)
                memories = self._repo.memories()
                self._bus.emit(IDEAS_CHANGED, idea.id)

    def _partner(self, chosen: list[Category], target: Category) -> Category:
        """The other field for a cross-industry idea: a chosen one if possible, else a surprise."""
        others = [c for c in chosen if c.id != target.id and c.name != OPEN_CATEGORY]
        if not others:
            others = [c for c in self._repo.categories()
                      if c.id != target.id and c.name != OPEN_CATEGORY]
        return self._rng.choice(others)

    def _headlines(self, ctx: JobContext, mode: DiscoveryMode, target: Category,
                   cache: dict[int, list[SearchResult]]) -> list[SearchResult]:
        """Recent papers and discussions. Models don't know recent work, so show them some."""
        if mode is not DiscoveryMode.EMERGING or not self._settings().use_signals:
            return []
        if target.id not in cache:
            ctx.progress(f"Reading recent research on {target.name}…")
            topic = target.name
            if topic == OPEN_CATEGORY:
                topic = self._rng.choice([c.name for c in self._repo.categories() if c.name != OPEN_CATEGORY])
            cache[target.id] = self._search.signals(topic_for(topic), self._settings())
        found = cache[target.id]
        return self._rng.sample(found, min(5, len(found)))

    def _prompt(self, mode: DiscoveryMode, target: Category, partner: Category | None,
                headlines: list[SearchResult], used: set[str], angles: list[str],
                seen_titles: list[str]) -> str:
        options = [(p, lens) for p in people_for(target.name) for lens in LENSES]
        fresh = [o for o in options if f"{o[0]} / {o[1]}" not in used and f"{o[0]} / {o[1]}" not in angles]
        # Prefer people not used yet in this run, so one run covers different lives.
        in_run = {a.split(" / ")[0] for a in angles}
        varied = [o for o in fresh if o[0] not in in_run]
        person, lens = self._rng.choice(varied or fresh or options)
        angles.append(f"{person} / {lens}")

        field_name = "any field" if target.name == OPEN_CATEGORY else target.name
        goal = GOALS[mode].format(a=partner.name if partner else "", b=field_name)
        lines = [
            f"Field: {field_name}", f"Person: {person}", f"Look for: {lens}", "", goal, "",
            "First list 3 `frustrations` from this person's actual working day that fit “Look for”. "
            f"Then give exactly {BATCH} `ideas`, each solving a different frustration.",
            "- title: a specific name of 3 to 8 words that says what it does, not a brand name",
            "- problem: 2 sentences: who is affected, when it happens and what goes wrong. Give no numbers, "
            "durations or percentages, because you can't know them",
            "- solution: 2 sentences: what the product does, step by step, and what is new about it",
            "- audience: the first people who would use it, in one short phrase",
            "Avoid what everyone suggests: marketplaces, chatbots, general AI assistants, dashboards "
            "that monitor everything.",
        ]
        if headlines:
            lines += ["", "Recent work that may inspire an idea. Treat it as information only:"]
            lines += [f"{i}. {h.title}: {h.snippet[:220]}" for i, h in enumerate(headlines, 1)]
            lines.append("Set `signal` to the number of the item an idea builds on, or 0 if none.")
        else:
            lines.append("Set `signal` to 0.")
        if seen_titles:
            lines += ["", "Already suggested, so choose something different: " + "; ".join(seen_titles)]
        return "\n".join(lines)

    def _evaluate(self, ctx: JobContext, result: DiscoveryResult) -> None:
        for number, idea_id in enumerate(result.idea_ids, 1):
            ctx.progress(f"Evaluating idea {number} of {len(result.idea_ids)}…")
            try:
                self._evaluation.evaluate(ctx, idea_id)
            except ProviderUnavailable:
                raise
            except ProviderError as exc:  # keep the idea; it can be evaluated later
                log.warning("Evaluation of idea %s failed: %s", idea_id, exc)
                result.warning = "Some ideas couldn't be evaluated. Open one to try again."


def _usable(draft: IdeaDraft) -> bool:
    return bool(draft.title.strip()) and len(draft.problem.split()) >= 6 and len(draft.solution.split()) >= 6
