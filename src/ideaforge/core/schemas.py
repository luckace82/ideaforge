"""Shared vocabulary and the shapes the AI must return.

The AI models are lenient on purpose: a small local model that writes one bad
entry should lose that entry, not the whole answer.
"""
from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field


class IdeaStatus(StrEnum):
    SAVED = "saved"
    SHORTLISTED = "shortlisted"
    RESEARCHING = "researching"
    PLANNED = "planned"
    BUILDING = "building"
    REJECTED = "rejected"


class DiscoveryMode(StrEnum):
    BUILD = "build"
    PROBLEMS = "problems"
    EMERGING = "emerging"
    CROSS = "cross"


MODE_LABELS = {
    DiscoveryMode.BUILD: "Things to build",
    DiscoveryMode.PROBLEMS: "Unsolved problems",
    DiscoveryMode.EMERGING: "New technology",
    DiscoveryMode.CROSS: "Cross-industry",
}


def _clamp_score(value: object) -> object:
    try:
        return max(1, min(5, round(float(value))))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return value


# The limits must come first: after a validator, Pydantic writes them as "ge" and "le",
# which aren't JSON Schema and are rejected or ignored by AI providers.
Score = Annotated[int, Field(ge=1, le=5), BeforeValidator(_clamp_score)]


# ---- What the AI returns -------------------------------------------------


class IdeaDraft(BaseModel):
    title: str
    problem: str
    solution: str
    audience: str
    signal: int = 0  # number of the headline that inspired it, 0 for none


class IdeaBatch(BaseModel):
    frustrations: list[str]  # first, so the model thinks before it proposes
    ideas: list[IdeaDraft]


class EvaluationDraft(BaseModel):
    existing_alternatives: list[str]
    novelty_assessment: str
    novelty_score: Score
    technical_feasibility: str
    feasibility_score: Score
    development_difficulty: str
    difficulty_score: Score
    potential_impact: str
    impact_score: Score
    monetization: str
    monetization_score: Score
    tech_stack: list[str]
    biggest_risk: str


class SearchPlan(BaseModel):
    product_query: str
    code_query: str
    paper_query: str


class SourceNote(BaseModel):
    source: int
    relation: Literal["competitor", "similar", "background", "unrelated"]


class ClaimDraft(BaseModel):
    source: int
    quote: str
    claim: str
    against_idea: bool


class ResearchDraft(BaseModel):
    source_notes: list[SourceNote]
    claims: list[ClaimDraft]
    hypotheses: list[str]
    already_exists: Literal["yes", "partly", "not_found"]
    explanation: str


# ---- What search providers return ----------------------------------------


class SearchResult(BaseModel):
    provider: str
    kind: Literal["product", "repository", "paper", "discussion"]
    title: str
    url: str
    snippet: str = ""
    published: date | None = None
    metric: str = ""


# ---- Scoring -------------------------------------------------------------

WEIGHTS = {"impact": 0.30, "feasibility": 0.25, "novelty": 0.20, "monetization": 0.15, "ease": 0.10}


def overall_score(evaluation: EvaluationDraft) -> int:
    """Combine the five ratings into 0-100. Code does this so it is always consistent."""
    parts = {
        "impact": evaluation.impact_score,
        "feasibility": evaluation.feasibility_score,
        "novelty": evaluation.novelty_score,
        "monetization": evaluation.monetization_score,
        "ease": 6 - evaluation.difficulty_score,
    }
    return round(sum(WEIGHTS[k] * (v - 1) / 4 for k, v in parts.items()) * 100)


def verdict(score: int) -> str:
    if score >= 70:
        return "Worth a closer look"
    if score >= 50:
        return "Promising, with open questions"
    return "Weak as it stands"
