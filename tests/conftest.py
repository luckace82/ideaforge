import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, Qt

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)  # the browser needs it

from ideaforge.context import AppContext
from ideaforge.core.jobs import JobContext
from ideaforge.core.schemas import EvaluationDraft, IdeaBatch, ResearchDraft, SearchPlan, SearchResult
from ideaforge.core.secrets import MemorySecretStore
from ideaforge.providers.base import AIProvider, ProviderStatus, ProviderUnavailable
from ideaforge.providers.search import SearchOutcome

TOPICS = [
    ("Shared pump booking log", "Farmers argue each week over who used the village pump.", "A phone log records every start and stop of the pump."),
    ("Exam hall seating planner", "Coordinators spend days arranging seats before every exam.", "It builds a seating chart from class lists and room sizes."),
    ("Vaccine fridge outage recorder", "Clinics discover spoiled vaccines on Monday after weekend blackouts.", "A cheap sensor stores temperatures and prints a report."),
    ("Invoice bank detail checker", "Accountants pay fraudsters when supplier bank details change by email.", "It compares new details with past payments and flags changes."),
    ("Beehive visit voice diary", "Beekeepers forget which hive had mites between distant sites.", "Spoken notes are attached to each hive and read back later."),
    ("Spare part photo matcher", "Repair shops order wrong washing machine parts from blurry labels.", "It matches a photo of the part against a catalogue offline."),
    ("Handover checklist for nurses", "Night nurses miss medication changes at the end of a shift.", "Each change becomes a line that the next nurse must confirm."),
    ("Roof solar callback triage", "Installers drive hours to find a tripped breaker on the roof.", "Customers answer guided questions before a visit is booked."),
]

EVALUATION = dict(
    existing_alternatives=["Paper notebook", "paper notebook", "Excel"], novelty_assessment="A new twist.",
    novelty_score=3, technical_feasibility="Standard tools.", feasibility_score=5,
    development_difficulty="About a month.", difficulty_score=2, potential_impact="Saves hours weekly.",
    impact_score=4, monetization="Some would pay.", monetization_score=3,
    tech_stack=["Python", "SQLite"], biggest_risk="Nobody changes their habits.")


class FakeProvider(AIProvider):
    name = "Fake"

    def __init__(self):
        self.ready = True
        self.next = 0
        self.prompts = []
        self.fail_on = {}  # schema -> exception
        self.batches = None  # overrides idea batches
        self.research = None
        self.can_embed = False
        self.before = lambda: None

    def status(self):
        return ProviderStatus(self.ready, "Ready" if self.ready else "Fake is offline.")

    def _complete(self, *args):
        raise NotImplementedError

    def generate(self, system, prompt, schema, ctx, **kwargs):
        ctx.check()
        self.before()
        self.prompts.append((schema, prompt))
        if not self.ready:
            raise ProviderUnavailable("Fake is offline.")
        if schema in self.fail_on:
            raise self.fail_on[schema]
        if schema is IdeaBatch:
            if self.batches is not None:
                return self.batches.pop(0)
            ideas = []
            for _ in range(2):
                title, problem, solution = TOPICS[self.next % len(TOPICS)]
                ideas.append(dict(title=title, problem=problem, solution=solution, audience="Early users", signal=1))
                self.next += 1
            return IdeaBatch(frustrations=["x"], ideas=ideas)
        if schema is EvaluationDraft:
            return EvaluationDraft(**EVALUATION)
        if schema is SearchPlan:
            return SearchPlan(product_query="pump sharing app", code_query="pump log", paper_query="irrigation sharing")
        if schema is ResearchDraft:
            return self.research or ResearchDraft(
                source_notes=[dict(source=1, relation="competitor"), dict(source=2, relation="background")],
                claims=[
                    dict(source=1, quote="records every pump start for farmer groups", claim="This already exists.", against_idea=True),
                    dict(source=1, quote="used by nine million farmers worldwide", claim="It is huge.", against_idea=True)],
                hypotheses=["Farmers may not own phones."], already_exists="yes", explanation="PumpLog does this.")
        raise AssertionError(schema)

    def embed(self, texts):
        return ("fake-embed", [[1.0, float(len(t)), 0.0] for t in texts]) if self.can_embed else None


RESULTS = [
    SearchResult(provider="DuckDuckGo", kind="product", title="PumpLog", url="https://pumplog.example/",
                 snippet="PumpLog records every pump start, for farmer groups. Shared village pump log for farmers."),
    SearchResult(provider="arXiv", kind="paper", title="Shared irrigation study", url="https://arxiv.org/abs/1",
                 snippet="We study pump sharing.", published="2025-03-01"),
]


class FakeSearch:
    def __init__(self):
        self.outcome = SearchOutcome(list(RESULTS), ["GitHub: no answer"])
        self.plans = []

    def search(self, plan, settings):
        self.plans.append(plan)
        return SearchOutcome(list(self.outcome.results), list(self.outcome.problems))

    def signals(self, topic, settings):
        return list(RESULTS)

    def close(self):
        pass


@pytest.fixture
def provider():
    return FakeProvider()


@pytest.fixture
def search():
    return FakeSearch()


@pytest.fixture
def app(tmp_path, provider, search):
    context = AppContext(tmp_path / "test.db", secrets=MemorySecretStore(), provider=provider, search=search)
    yield context
    context.close()


@pytest.fixture
def ctx():
    return JobContext()


@pytest.fixture
def cats(app):
    return {c.name: c.id for c in app.repo.categories()}
