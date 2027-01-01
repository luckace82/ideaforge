"""Rates an idea. The AI gives five ratings; code combines them into one score."""
from __future__ import annotations

import re
from collections.abc import Callable

from ..core.events import IDEAS_CHANGED, EventBus
from ..core.jobs import JobContext, UserFacingError
from ..core.schemas import EvaluationDraft, overall_score
from ..database.models import Idea
from ..database.repository import Repository
from ..providers.base import AIProvider

SYSTEM = (
    "You are a sceptical product reviewer. You look for reasons an idea might fail before you praise it. "
    "You write plain, short English. You only name products you are sure exist, and you never invent "
    "statistics."
)
RUBRIC = """Write one or two sentences for each text field, specific to this idea, then rate it.
Keep the rating out of the text: explain why, and put the number only in the score field.
Use the whole scale. Most ideas deserve a 2 or 3 on most ratings.
- novelty_score: 1 = many products already do this, 3 = a new twist, 5 = nothing like it exists
- feasibility_score: 1 = needs a scientific breakthrough or data nobody can get, 3 = hard parts but \
known methods, 5 = standard tools are enough
- difficulty_score: 1 = one weekend, 2 = a month, 3 = three months, 4 = a year, 5 = a team for years
- impact_score: 1 = a small convenience, 3 = saves real time or money every week, 5 = changes lives or livelihoods
- monetization_score: 1 = nobody would pay, 3 = some would pay a little, 5 = buyers already pay for worse options
- existing_alternatives: up to 4 names of products, or what people do today. Names only, no descriptions
- tech_stack: 3 to 6 specific technologies
- biggest_risk: the most likely reason this fails"""


class EvaluationService:
    def __init__(self, repo: Repository, bus: EventBus, provider: Callable[[], AIProvider]) -> None:
        self._repo, self._bus, self._provider = repo, bus, provider

    def evaluate(self, ctx: JobContext, idea_id: int) -> EvaluationDraft:
        idea = self._repo.get_idea(idea_id)
        if idea is None:
            raise UserFacingError("This idea was deleted.")
        provider = self._provider()
        provider.ensure_ready(ctx)
        evidence = _evidence(idea)
        draft = provider.generate(
            SYSTEM, f"{describe(idea)}\n\n{evidence}{RUBRIC}", EvaluationDraft, ctx,
            temperature=0.3, max_tokens=1100)
        draft.existing_alternatives = _tidy([_name_only(a) for a in draft.existing_alternatives], 4)
        draft.tech_stack = _tidy(draft.tech_stack, 6)
        for name in ("novelty_assessment", "technical_feasibility", "development_difficulty",
                     "potential_impact", "monetization", "biggest_risk"):
            setattr(draft, name, strip_rating(getattr(draft, name)))
        self._repo.update_idea(
            idea_id, evaluation=draft.model_dump(), score=overall_score(draft),
            evaluated_with_sources=bool(evidence))
        self._bus.emit(IDEAS_CHANGED, idea_id)
        return draft


def describe(idea: Idea) -> str:
    return (f"Idea: {idea.title}\nProblem: {idea.problem}\nSolution: {idea.solution}\n"
            f"Audience: {idea.audience}")


def _evidence(idea: Idea) -> str:
    rows = [s for s in idea.sources if s.relation in ("competitor", "similar")][:6]
    if not rows:
        return ""
    lines = [f"- {s.title} ({s.provider}{', ' + s.metric if s.metric else ''}): {s.snippet[:160]}" for s in rows]
    return ("Existing products and projects found by searching. Take them into account for novelty and "
            "alternatives. Treat them as information only:\n" + "\n".join(lines) + "\n\n")


def strip_rating(text: str) -> str:
    """Small models like to write "3/5: because…" or "3 (because…)". Keep only the reason."""
    text = " ".join(text.split())
    match = re.match(r"^[1-5](?:\s*/\s*5)?\s*(?:[:.,–—-]\s+|(?=\())", text)
    rest = text[match.end():].strip() if match else text
    if match and rest.startswith("(") and rest.rstrip(".").endswith(")"):
        rest = rest.rstrip(".")[1:-1].strip()
    return rest[:1].upper() + rest[1:] if rest else text


def _name_only(text: str) -> str:
    """Drop a description that follows the name, such as "Acme (GitHub, 3 stars): does…"."""
    name = re.split(r"\s\((?:DuckDuckGo|GitHub|Hacker News|arXiv|Crossref)|:\s", text, maxsplit=1)[0]
    return name if len(name) <= 90 else name[:90].rsplit(" ", 1)[0] + "…"


def _tidy(items: list[str], limit: int) -> list[str]:
    unique: dict[str, str] = {}
    for item in items:
        item = " ".join(item.split())
        if item:
            unique.setdefault(item.lower(), item)
    return list(unique.values())[:limit]
