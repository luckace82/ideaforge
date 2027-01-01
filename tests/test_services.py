import pytest

from conftest import EVALUATION, TOPICS
from ideaforge.core.jobs import Cancelled, UserFacingError
from ideaforge.core.schemas import (
    DiscoveryMode, EvaluationDraft, IdeaBatch, ResearchDraft, SearchPlan, overall_score)
from ideaforge.database.repository import IdeaFilter
from ideaforge.providers.base import ProviderError, ProviderUnavailable
from ideaforge.providers.search import SearchOutcome
from ideaforge.services import similarity
from ideaforge.services.catalog import CATALOG, LENSES, OPEN_CATEGORY, people_for
from ideaforge.services.research_service import check_claims, fallback_plan

INBOX = IdeaFilter(saved=False)


def batch(*rows):
    return IdeaBatch(frustrations=[], ideas=[
        dict(title=t, problem=p, solution=s, audience="a") for t, p, s in rows])


# ---- discovery ----

def test_discovery_creates_evaluated_ideas(app, ctx, cats):
    result = app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Agriculture"], cats["Education"]], 4)
    ideas = app.repo.find_ideas(INBOX)
    assert len(result.idea_ids) == len(ideas) == 4
    assert all(i.evaluation and i.score == overall_score(EvaluationDraft(**EVALUATION)) for i in ideas)
    assert {c.name for i in ideas for c in i.categories} == {"Agriculture", "Education"}
    run = app.repo.recent_runs()[0]
    assert (run.created, run.duplicates, run.error) == (4, 0, "")
    people = [a.split(" / ")[0] for a in run.angles]
    assert len(people) == len(set(people)) == 2


def test_exact_count_is_respected(app, ctx, cats):
    assert len(app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Education"]], 3).idea_ids) == 3


def test_repeats_are_skipped_even_after_deletion(app, ctx, cats, provider):
    first = app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Agriculture"]], 2)
    app.ideas.dismiss(first.idea_ids[0])
    app.ideas.delete(first.idea_ids[1])
    provider.next = 0  # the AI says the same things again
    second = app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Agriculture"]], 2)
    assert second.duplicates == 2
    assert {app.repo.get_idea(i).title for i in second.idea_ids} == {TOPICS[2][0], TOPICS[3][0]}


def test_only_repeats_gives_a_helpful_message(app, ctx, cats, provider):
    app.ideas.create(title=TOPICS[0][0], problem=TOPICS[0][1], solution=TOPICS[0][2])
    provider.batches = [batch(TOPICS[0], TOPICS[0]) for _ in range(20)]
    with pytest.raises(UserFacingError, match="too close"):
        app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Agriculture"]], 2)


def test_empty_ideas_are_dropped(app, ctx, cats, provider):
    provider.batches = [batch(("", "", ""), ("Title only", "short", "short")), batch(TOPICS[1], TOPICS[2])]
    result = app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Agriculture"]], 2)
    assert len(result.idea_ids) == 2


def test_cross_industry_uses_two_fields(app, ctx, cats, provider):
    app.discovery.discover(ctx, DiscoveryMode.CROSS, [cats["Agriculture"]], 2)
    assert all(len(i.categories) == 2 for i in app.repo.find_ideas(INBOX))
    assert "Take a method that is routine in" in provider.prompts[0][1]


def test_new_technology_keeps_its_inspiration(app, ctx, cats, provider):
    app.discovery.discover(ctx, DiscoveryMode.EMERGING, [cats["Agriculture"]], 2)
    idea = app.repo.find_ideas(INBOX)[0]
    assert [s.relation for s in idea.sources] == ["inspiration"]
    app.research.research(ctx, idea.id)
    after = app.repo.get_idea(idea.id)
    assert "inspiration" in {s.relation for s in after.sources}
    assert len({s.url for s in after.sources}) == len(after.sources)


def test_open_exploration_and_custom_categories_work(app, ctx, cats):
    custom = app.ideas.add_category("Beekeeping")
    for category in (cats[OPEN_CATEGORY], custom.id):
        for mode in DiscoveryMode:
            app.repo.forget_deleted()
            for idea in app.repo.find_ideas(IdeaFilter(saved=None)):
                app.repo.delete_idea(idea.id)
            app.repo.forget_deleted()
            assert app.discovery.discover(ctx, mode, [category], 1).idea_ids
    assert people_for("Beekeeping")[0].endswith("Beekeeping")


def test_offline_ai_fails_clearly(app, ctx, cats, provider):
    provider.ready = False
    with pytest.raises(ProviderUnavailable, match="offline"):
        app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Education"]], 2)
    assert app.repo.recent_runs() == []
    with pytest.raises(UserFacingError, match="category"):
        app.discovery.discover(ctx, DiscoveryMode.BUILD, [], 2)


def test_ideas_survive_when_evaluation_fails(app, ctx, cats, provider):
    provider.fail_on[EvaluationDraft] = ProviderError("bad answer")
    result = app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Education"]], 2)
    assert len(result.idea_ids) == 2 and "couldn't be evaluated" in result.warning


def test_stopping_keeps_ideas_found_so_far(app, ctx, cats, provider):
    calls = []
    provider.before = lambda: (calls.append(1), ctx.cancel() if len(calls) == 2 else None)
    with pytest.raises(Cancelled):
        app.discovery.discover(ctx, DiscoveryMode.BUILD, [cats["Education"]], 6)
    assert app.repo.count_ideas(INBOX) >= 2
    assert app.repo.recent_runs()[0].error == "Stopped"


def test_catalog_is_complete():
    assert len(CATALOG) == 13
    for name in CATALOG:
        assert len(people_for(name)) >= 6
    assert len(LENSES) == len(set(LENSES))


# ---- similarity ----

def test_semantic_duplicates_use_embeddings(app, provider):
    provider.can_embed = True
    app.ideas.create(title="Alpha", problem="leaf disease photos")
    memories = app.ideas.load_memory()
    assert memories[0].embed_model == "fake-embed"
    assert app.repo.memories()[0].embedding  # filled in and stored
    item = app.ideas.embed(["totally different words here"])[0]
    assert app.ideas.find_duplicate("Beta", "totally different words here", item, memories)


def test_word_comparison():
    a = "Crop disease photo app. Farmers photograph sick leaves to identify disease."
    assert similarity.lexical(a, "Farmers photograph leaves. Identify crop disease from a photo.") > 0.6
    assert similarity.lexical(a, "Exam seating planner for schools") < 0.1
    assert similarity.same_title("Pump Logs", "pump log")
    assert not similarity.same_title("the app", "a tool")
    assert similarity.cosine(similarity.pack([3, 4]), similarity.pack([6, 8])) == pytest.approx(1)
    assert similarity.cosine(similarity.pack([0, 0]), similarity.pack([1, 0])) == 0


def test_related_ideas(app):
    a = app.ideas.create(title="Pump booking log", problem="Village irrigation pump disputes")
    b = app.ideas.create(title="Irrigation pump timer", problem="Village pump runs too long")
    app.ideas.create(title="Essay marker", problem="Teachers mark essays")
    assert [i.id for i, _ in app.ideas.related(a.id)] == [b.id]
    app.ideas.dismiss(b.id)
    assert app.ideas.related(a.id) == []


# ---- evaluation ----

def test_overall_score_range():
    best = dict(novelty_score=5, feasibility_score=5, difficulty_score=1, impact_score=5, monetization_score=5)
    worst = dict(novelty_score=1, feasibility_score=1, difficulty_score=5, impact_score=1, monetization_score=1)
    assert overall_score(EvaluationDraft(**EVALUATION | best)) == 100
    assert overall_score(EvaluationDraft(**EVALUATION | worst)) == 0
    assert EvaluationDraft(**EVALUATION | {"novelty_score": "9"}).novelty_score == 5
    with pytest.raises(ValueError):
        EvaluationDraft(**EVALUATION | {"novelty_score": "high"})


def test_evaluation_tidies_lists(app, ctx):
    idea = app.ideas.create(title="Pump log")
    app.evaluation.evaluate(ctx, idea.id)
    assert app.repo.get_idea(idea.id).evaluation["existing_alternatives"] == ["Paper notebook", "Excel"]


# ---- research ----

def test_research_separates_fact_from_guess(app, ctx):
    idea = app.ideas.create(title="Pump log", problem="Farmers argue about the pump")
    app.evaluation.evaluate(ctx, idea.id)
    app.research.research(ctx, idea.id)
    idea = app.repo.get_idea(idea.id)
    kinds = {f.text: (f.kind, f.against, bool(f.source)) for f in idea.findings}
    assert kinds["This already exists."] == ("verified", True, True)  # quote is in the source
    assert kinds["It is huge."] == ("hypothesis", True, False)  # quote was made up
    assert kinds["Farmers may not own phones."][0] == "hypothesis"
    assert idea.research["already_exists"] == "yes"
    assert idea.research["problems"] == ["GitHub: no answer"]
    assert {s.published.isoformat() for s in idea.sources if s.published} == {"2025-03-01"}
    assert idea.evaluated_with_sources


def test_research_again_replaces_instead_of_piling_up(app, ctx):
    idea = app.ideas.create(title="Pump log")
    app.research.research(ctx, idea.id)
    app.research.research(ctx, idea.id)
    idea = app.repo.get_idea(idea.id)
    assert (len(idea.sources), len(idea.findings)) == (2, 3)


def test_research_without_ai_still_collects_sources(app, ctx, provider):
    provider.ready = False
    idea = app.ideas.create(title="Village pump sharing log", problem="Farmers argue")
    app.research.research(ctx, idea.id)
    idea = app.repo.get_idea(idea.id)
    assert len(idea.sources) == 2 and idea.findings == []
    assert idea.research["already_exists"] == "unknown"
    assert idea.research["ai_problem"] == "Fake is offline."


def test_failed_search_keeps_earlier_research(app, ctx, search):
    idea = app.ideas.create(title="Pump log")
    app.research.research(ctx, idea.id)
    search.outcome = SearchOutcome([], ["GitHub: no answer", "arXiv: no answer"])
    with pytest.raises(UserFacingError, match="nothing was changed"):
        app.research.research(ctx, idea.id)
    assert len(app.repo.get_idea(idea.id).sources) == 2


def test_existence_answer_matches_the_notes(app, ctx, provider):
    provider.research = ResearchDraft(source_notes=[dict(source=1, relation="unrelated"), dict(source=77, relation="competitor")],
                                      claims=[], hypotheses=[], already_exists="yes", explanation="")
    idea = app.ideas.create(title="Pump log")
    assert app.research.research(ctx, idea.id)["already_exists"] == "not_found"


def test_quotes_must_be_whole_words_and_long_enough(search):
    def kind(quote, source=1):
        draft = ResearchDraft(source_notes=[], hypotheses=[], already_exists="partly", explanation="", claims=[
            dict(source=source, quote=quote, claim="c", against_idea=False)])
        return check_claims(draft, search.outcome.results)[1][0]["kind"]

    assert kind("“PumpLog records EVERY pump start”") == "verified"
    assert kind("pump start") == "hypothesis"
    assert kind("og records every pump star") == "hypothesis"
    assert kind("PumpLog records every pump start", source=2) == "hypothesis"
    assert kind("PumpLog records every pump start", source=9) == "hypothesis"


def test_competitors_count_as_evidence_against(search):
    draft = ResearchDraft(
        source_notes=[dict(source=1, relation="competitor")], hypotheses=[], already_exists="yes", explanation="",
        claims=[dict(source=1, quote="PumpLog records every pump start", claim="c", against_idea=False)])
    assert check_claims(draft, search.outcome.results)[1][0]["against"]


def test_quick_search_and_plan(app, ctx, search):
    assert len(app.research.quick_search(ctx, "shared pump log for farmers").results) == 2
    with pytest.raises(UserFacingError):
        app.research.quick_search(ctx, " ?! ")
    assert fallback_plan("An app that helps farmers share a water pump").product_query == "farmers share water pump"


def test_bad_plan_falls_back(app, ctx, provider, search):
    provider.fail_on[SearchPlan] = ProviderError("no")
    idea = app.ideas.create(title="Village pump log")
    app.research.research(ctx, idea.id)
    assert search.plans[-1].product_query == "village pump log"


# ---- export ----

def test_markdown_export(app, ctx, cats):
    idea = app.ideas.create(title="Pump log", problem="Disputes", category_ids=[cats["Agriculture"]])
    app.ideas.set_notes(idea.id, "Call Hari")
    app.evaluation.evaluate(ctx, idea.id)
    app.research.research(ctx, idea.id)
    text = app.ideas.to_markdown(idea.id)
    for expected in ("# Pump log", "Agriculture", "## Evaluation", "### Evidence against", "AI hypotheses (unverified)",
                     "https://pumplog.example/", "2025-03-01", "Call Hari"):
        assert expected in text


def test_ratings_are_stripped_from_text():
    from ideaforge.services.evaluation_service import strip_rating
    assert strip_rating("2 (a new app, but common)") == "A new app, but common"
    assert strip_rating("3/5: known methods.") == "Known methods."
    assert strip_rating("3 months of work") == "3 months of work"
    assert strip_rating("4") == "4"
    from ideaforge.services.evaluation_service import _name_only
    assert _name_only("Grade (Pro) - AI (GitHub, 3 stars): marks essays") == "Grade (Pro) - AI"
    assert _name_only("Paper notebook") == "Paper notebook"


def test_source_numbers_become_titles(search):
    from ideaforge.services.research_service import name_sources
    results = search.outcome.results
    assert name_sources("Because source 1 and 2 overlap.", results) == "Because “PumpLog” and “Shared irrigation study” overlap."
    assert name_sources("Like Source [1].", results) == "Like “PumpLog”."
    assert name_sources("As [2] says", results) == "As “Shared irrigation study” says"
    assert name_sources("A source (1) and (2) match", results) == "A “PumpLog” and “Shared irrigation study” match"
    assert name_sources("source 9", results) == "one source"
    assert name_sources("It has 2 sources of power", results) == "It has 2 sources of power"
