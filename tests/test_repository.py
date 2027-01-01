from datetime import datetime

import pytest

from ideaforge.core.config import Settings
from ideaforge.core.jobs import UserFacingError
from ideaforge.database.repository import IdeaFilter, Repository


def test_ideas_persist_after_reopening(tmp_path):
    repo = Repository(tmp_path / "a.db")
    repo.seed_categories(["Energy"])
    category = repo.categories()[0]
    idea = repo.add_idea(title="Solar log", problem="p", category_ids=[category.id], saved=True)
    repo.set_idea_labels(idea.id, tags=["#Solar", "solar", " home  use "])
    repo.close()

    again = Repository(tmp_path / "a.db")
    found = again.find_ideas()
    assert [i.title for i in found] == ["Solar log"]
    assert [c.name for c in found[0].categories] == ["Energy"]
    assert [t.name for t in found[0].tags] == ["home use", "Solar"]
    assert found[0].created_at.tzinfo is not None
    again.close()


def test_search_and_filters(app, cats):
    a = app.ideas.create(title="Crop scanner", problem="Leaf 100% disease", category_ids=[cats["Agriculture"]], tags=["mobile"])
    b = app.ideas.create(title="Essay marker", solution="marks essays", category_ids=[cats["Education"]])
    app.repo.update_idea(b.id, score=80, notes="ask Teacher friends", status="shortlisted")

    def titles(**kwargs):
        return [i.title for i in app.repo.find_ideas(IdeaFilter(**kwargs))]

    assert titles(text="LEAF crop") == ["Crop scanner"]
    assert titles(text="teacher") == ["Essay marker"]
    assert titles(text="mobile") == ["Crop scanner"]
    assert titles(text="100%") == ["Crop scanner"]
    assert titles(text="%") == ["Crop scanner"]
    assert titles(text="_") == []
    assert titles(text="education") == ["Essay marker"]
    assert titles(category_id=cats["Agriculture"]) == ["Crop scanner"]
    assert titles(tag="mobile") == ["Crop scanner"]
    assert titles(status="shortlisted") == ["Essay marker"]
    assert titles(min_score=70) == ["Essay marker"]
    assert titles(order="title") == ["Crop scanner", "Essay marker"]
    assert titles(order="score") == ["Essay marker", "Crop scanner"]
    assert app.repo.count_ideas(IdeaFilter(text="crop")) == 1
    assert a.saved


def test_delete_removes_details_but_keeps_memory(app, ctx, cats):
    idea = app.ideas.create(title="Shared pump log", problem="pump")
    app.research.research(ctx, idea.id)
    app.ideas.delete(idea.id)
    with app.repo.engine.connect() as conn:
        for table in ("sources", "findings", "ideas"):
            assert conn.exec_driver_sql(f"select count(*) from {table}").scalar() == 0
    assert [m.title for m in app.repo.memories()] == ["Shared pump log"]
    assert app.repo.forget_deleted() == 1
    assert app.repo.memories() == []


def test_custom_categories(app, cats):
    category = app.ideas.add_category("  Urban   Farming ")
    assert category.name == "Urban Farming"
    with pytest.raises(UserFacingError, match="already"):
        app.ideas.add_category("urban farming")
    with pytest.raises(UserFacingError, match="Built-in"):
        app.ideas.delete_category(cats["Energy and Environment"])
    idea = app.ideas.create(title="Roof garden", category_ids=[category.id])
    app.ideas.delete_category(category.id)
    assert app.repo.get_idea(idea.id).categories == []


def test_settings_round_trip_and_bad_values(app):
    app.repo.save_settings(Settings(ideas_per_run=7, ollama_url="http://host:1/"))
    assert app.repo.load_settings().ideas_per_run == 7
    assert app.repo.load_settings().ollama_url == "http://host:1"
    with app.repo.engine.begin() as conn:
        conn.exec_driver_sql("update settings set value='999' where key='ideas_per_run'")
    assert app.repo.load_settings().ideas_per_run == 4
    with pytest.raises(ValueError):
        Settings(ollama_url="file:///etc/passwd")


def test_backup_is_a_usable_copy(app, tmp_path):
    app.ideas.create(title="Keep me")
    app.repo.backup(tmp_path / "copy.db")
    copy = Repository(tmp_path / "copy.db")
    assert [i.title for i in copy.find_ideas()] == ["Keep me"]
    copy.close()
    with pytest.raises(UserFacingError):
        app.repo.backup(app.repo.path)


def test_newer_database_is_refused(tmp_path):
    repo = Repository(tmp_path / "n.db")
    with repo.engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA user_version=99")
    repo.close()
    with pytest.raises(UserFacingError, match="newer version"):
        Repository(tmp_path / "n.db")


def test_naive_datetimes_are_rejected(app):
    idea = app.ideas.create(title="x")
    with pytest.raises(Exception, match="time zone"):
        app.repo.update_idea(idea.id, researched_at=datetime(2026, 1, 1))


def test_updating_a_deleted_idea_is_harmless(app):
    app.repo.update_idea(12345, notes="late job")
    app.repo.save_research(12345, [], [], {})
