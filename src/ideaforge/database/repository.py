"""The only module that talks to the database.

Objects it returns are detached: safe to read from any thread, and changes to
them are not saved. Use the repository's methods to change things.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, delete, event, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import Settings
from ..core.jobs import UserFacingError
from ..core.schemas import SearchResult
from .models import (
    SCHEMA_VERSION, Base, Category, DiscoveryRun, Finding, Idea, IdeaMemory, Schedule, Setting,
    Source, Tag, utcnow,
)

IDEA_FIELDS = {
    "title", "problem", "solution", "audience", "notes", "saved", "dismissed", "status",
    "evaluation", "score", "evaluated_with_sources", "research", "researched_at",
}
CONTENT_FIELDS = {"title", "problem", "solution", "audience"}


@dataclass(frozen=True)
class IdeaFilter:
    text: str = ""
    status: str | None = None
    category_id: int | None = None
    tag: str | None = None
    saved: bool | None = True
    dismissed: bool | None = None
    min_score: int | None = None
    researched: bool | None = None
    run_id: int | None = None
    order: str = "newest"  # newest, updated, score, title, researched


def idea_text(title: str, problem: str, solution: str) -> str:
    return f"{title}. {problem} {solution}".strip()


class Repository:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.engine = create_engine(f"sqlite:///{self.path}", connect_args={"timeout": 15})

        @event.listens_for(self.engine, "connect")
        def _pragmas(conn: sqlite3.Connection, _: Any) -> None:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")

        self._sessions = sessionmaker(self.engine, expire_on_commit=False)
        self._prepare()

    def _prepare(self) -> None:
        with self.engine.begin() as conn:
            version = conn.exec_driver_sql("PRAGMA user_version").scalar_one()
            if version > SCHEMA_VERSION:
                raise UserFacingError(
                    "This database was made by a newer version of IdeaForge. Update the app to open it.")
            # Later versions add their ALTER statements here, keyed on `version`.
            Base.metadata.create_all(conn)
            conn.exec_driver_sql(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def _session(self) -> Iterator[Session]:
        with self._sessions.begin() as session:
            yield session

    def close(self) -> None:
        self.engine.dispose()

    def backup(self, target: Path) -> None:
        """Copy the live database safely, including changes still in the WAL file."""
        if target.resolve() == self.path.resolve():
            raise UserFacingError("Choose a different file: that is the database in use.")
        source = sqlite3.connect(self.path)
        try:
            dest = sqlite3.connect(target)
            try:
                source.backup(dest)
            finally:
                dest.close()
        finally:
            source.close()

    # ---- settings ----

    def load_settings(self) -> Settings:
        with self._session() as s:
            stored = {row.key: row.value for row in s.scalars(select(Setting))}
        settings = Settings()
        for key, value in stored.items():
            if key in Settings.model_fields:
                try:
                    setattr(settings, key, value)
                except ValueError:
                    pass  # a value that no longer validates falls back to the default
        return settings

    def save_settings(self, settings: Settings) -> None:
        with self._session() as s:
            for key, value in settings.model_dump(mode="json").items():
                s.merge(Setting(key=key, value=value))

    # ---- categories and tags ----

    def categories(self) -> list[Category]:
        with self._session() as s:
            return list(s.scalars(select(Category).order_by(Category.custom, Category.id)))

    def seed_categories(self, names: Iterable[str]) -> None:
        with self._session() as s:
            known = {n.lower() for n in s.scalars(select(Category.name))}
            s.add_all(Category(name=n) for n in names if n.lower() not in known)

    def add_category(self, name: str) -> Category:
        name = " ".join(name.split())[:80]
        if not name:
            raise UserFacingError("Enter a name for the category.")
        with self._session() as s:
            if s.scalar(select(Category).where(Category.name == name)):
                raise UserFacingError(f"You already have a category called “{name}”.")
            category = Category(name=name, custom=True)
            s.add(category)
        return category

    def delete_category(self, category_id: int) -> None:
        with self._session() as s:
            category = s.get(Category, category_id)
            if category is None:
                return
            if not category.custom:
                raise UserFacingError("Built-in categories can't be removed.")
            s.delete(category)
            for schedule in s.scalars(select(Schedule)):
                if category_id in schedule.category_ids:
                    schedule.category_ids = [c for c in schedule.category_ids if c != category_id]

    def set_favorites(self, category_ids: Iterable[int]) -> None:
        ids = set(category_ids)
        with self._session() as s:
            for category in s.scalars(select(Category)):
                category.favorite = category.id in ids

    def category_counts(self) -> dict[int, int]:
        """Saved ideas per category."""
        from .models import idea_categories as link

        with self._session() as s:
            rows = s.execute(
                select(link.c.category_id, func.count()).join(Idea, Idea.id == link.c.idea_id)
                .where(Idea.saved).group_by(link.c.category_id))
            return {category_id: count for category_id, count in rows}

    def tags(self) -> list[str]:
        """Tags in use."""
        from .models import idea_tags as link

        with self._session() as s:
            return list(s.scalars(
                select(Tag.name).where(Tag.id.in_(select(link.c.tag_id))).order_by(Tag.name)))

    # ---- ideas ----

    def add_idea(
        self, *, title: str, problem: str = "", solution: str = "", audience: str = "",
        category_ids: Iterable[int] = (), origin: str = "manual", saved: bool = False,
        run_id: int | None = None, embedding: bytes | None = None, embed_model: str = "",
        inspiration: SearchResult | None = None,
    ) -> Idea:
        title = " ".join(title.split())[:200]
        if not title:
            raise UserFacingError("Give the idea a title.")
        with self._session() as s:
            idea = Idea(
                title=title, problem=problem.strip(), solution=solution.strip(),
                audience=audience.strip(), origin=origin, saved=saved, run_id=run_id,
                categories=list(s.scalars(select(Category).where(Category.id.in_(list(category_ids))))),
            )
            if inspiration:
                idea.sources.append(Source(relation="inspiration", **inspiration.model_dump()))
            s.add(idea)
            s.flush()
            s.add(IdeaMemory(
                idea_id=idea.id, title=title, text=idea_text(title, problem, solution),
                embedding=embedding, embed_model=embed_model))
            idea_id = idea.id
        return self.get_idea(idea_id)  # type: ignore[return-value]

    def get_idea(self, idea_id: int) -> Idea | None:
        with self._session() as s:
            return s.get(Idea, idea_id)

    def update_idea(self, idea_id: int, **changes: Any) -> None:
        unknown = set(changes) - IDEA_FIELDS
        if unknown:
            raise ValueError(f"Unknown idea fields: {sorted(unknown)}")
        if "title" in changes:
            changes["title"] = " ".join(changes["title"].split())[:200]
            if not changes["title"]:
                raise UserFacingError("Give the idea a title.")
        with self._session() as s:
            idea = s.get(Idea, idea_id)
            if idea is None:
                return  # deleted while a job was working on it
            for key, value in changes.items():
                setattr(idea, key, value)
            if CONTENT_FIELDS & set(changes):
                memory = s.scalar(select(IdeaMemory).where(IdeaMemory.idea_id == idea_id))
                text = idea_text(idea.title, idea.problem, idea.solution)
                if memory and memory.text != text:
                    memory.title, memory.text = idea.title, text
                    memory.embedding, memory.embed_model = None, ""

    def set_idea_labels(
        self, idea_id: int, *, tags: Iterable[str] | None = None,
        category_ids: Iterable[int] | None = None,
    ) -> None:
        with self._session() as s:
            idea = s.get(Idea, idea_id)
            if idea is None:
                return
            if category_ids is not None:
                idea.categories = list(
                    s.scalars(select(Category).where(Category.id.in_(list(category_ids)))))
            if tags is not None:
                wanted: dict[str, str] = {}
                for raw in tags:
                    name = " ".join(raw.replace("#", " ").split())[:40]
                    if name:
                        wanted.setdefault(name.lower(), name)
                result = []
                for name in wanted.values():
                    tag = s.scalar(select(Tag).where(Tag.name == name))
                    if tag is None:
                        tag = Tag(name=name)
                        s.add(tag)
                    result.append(tag)
                idea.tags = result
            idea.updated_at = utcnow()

    def delete_idea(self, idea_id: int) -> None:
        with self._session() as s:
            idea = s.get(Idea, idea_id)
            if idea:
                s.delete(idea)

    def _where(self, f: IdeaFilter) -> list[Any]:
        where: list[Any] = []
        for word in f.text.split():
            like = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            columns = (Idea.title, Idea.problem, Idea.solution, Idea.audience, Idea.notes)
            where.append(or_(
                *(c.ilike(like, escape="\\") for c in columns),
                Idea.tags.any(Tag.name.ilike(like, escape="\\")),
                Idea.categories.any(Category.name.ilike(like, escape="\\"))))
        if f.status:
            where.append(Idea.status == f.status)
        if f.category_id:
            where.append(Idea.categories.any(Category.id == f.category_id))
        if f.tag:
            where.append(Idea.tags.any(Tag.name == f.tag))
        if f.saved is not None:
            where.append(Idea.saved == f.saved)
        if f.dismissed is not None:
            where.append(Idea.dismissed == f.dismissed)
        if f.min_score:
            where.append(Idea.score >= f.min_score)
        if f.researched is not None:
            where.append(Idea.researched_at.is_not(None) if f.researched
                         else Idea.researched_at.is_(None))
        if f.run_id is not None:
            where.append(Idea.run_id == f.run_id)
        return where

    def find_ideas(self, f: IdeaFilter = IdeaFilter(), limit: int = 50, offset: int = 0) -> list[Idea]:
        order = {
            "newest": Idea.created_at.desc(), "updated": Idea.updated_at.desc(),
            "score": Idea.score.desc().nulls_last(), "title": func.lower(Idea.title),
            "researched": Idea.researched_at.desc().nulls_last(),
        }[f.order]
        with self._session() as s:
            return list(s.scalars(
                select(Idea).where(*self._where(f)).order_by(order, Idea.id.desc())
                .limit(limit).offset(offset)))

    def count_ideas(self, f: IdeaFilter = IdeaFilter()) -> int:
        with self._session() as s:
            return s.scalar(select(func.count()).select_from(Idea).where(*self._where(f))) or 0

    # ---- memory of past suggestions ----

    def memories(self) -> list[IdeaMemory]:
        with self._session() as s:
            return list(s.scalars(select(IdeaMemory).order_by(IdeaMemory.id)))

    def set_embeddings(self, vectors: dict[int, bytes], model: str) -> None:
        with self._session() as s:
            for memory_id, vector in vectors.items():
                s.execute(update(IdeaMemory).where(IdeaMemory.id == memory_id)
                          .values(embedding=vector, embed_model=model))

    def forget_deleted(self) -> int:
        """Drop the memory of ideas that no longer exist, so they may come up again."""
        with self._session() as s:
            return s.execute(delete(IdeaMemory).where(IdeaMemory.idea_id.is_(None))).rowcount

    # ---- research ----

    def save_research(
        self, idea_id: int, results: list[tuple[SearchResult, str]],
        findings: list[dict[str, Any]], summary: dict[str, Any],
    ) -> None:
        """Replace an idea's research. Inspiration sources are kept."""
        with self._session() as s:
            idea = s.get(Idea, idea_id)
            if idea is None:
                return
            s.execute(delete(Finding).where(Finding.idea_id == idea_id))
            s.execute(delete(Source).where(
                Source.idea_id == idea_id, Source.relation != "inspiration"))
            kept = {x.url: x for x in s.scalars(
                select(Source).where(Source.idea_id == idea_id))}
            by_url: dict[str, Source] = dict(kept)
            for result, relation in results:
                if result.url not in by_url:
                    row = Source(idea_id=idea_id, relation=relation, **result.model_dump())
                    s.add(row)
                    by_url[result.url] = row
            s.flush()
            for item in findings:
                url = item.get("url")
                s.add(Finding(
                    idea_id=idea_id, source_id=by_url[url].id if url else None, kind=item["kind"],
                    against=item["against"], text=item["text"], quote=item.get("quote", "")))
            idea.research = summary
            idea.researched_at = utcnow()

    # ---- discovery runs ----

    def start_run(self, mode: str, schedule_id: int | None) -> int:
        with self._session() as s:
            if schedule_id is not None and s.get(Schedule, schedule_id) is None:
                schedule_id = None
            run = DiscoveryRun(mode=mode, schedule_id=schedule_id)
            s.add(run)
            s.flush()
            return run.id

    def finish_run(self, run_id: int, **changes: Any) -> None:
        with self._session() as s:
            s.execute(update(DiscoveryRun).where(DiscoveryRun.id == run_id)
                      .values(finished_at=utcnow(), **changes))

    def recent_runs(self, limit: int = 10) -> list[DiscoveryRun]:
        with self._session() as s:
            return list(s.scalars(
                select(DiscoveryRun).order_by(DiscoveryRun.id.desc()).limit(limit)))

    # ---- schedules ----

    def schedules(self) -> list[Schedule]:
        with self._session() as s:
            return list(s.scalars(select(Schedule).order_by(Schedule.id)))

    def get_schedule(self, schedule_id: int) -> Schedule | None:
        with self._session() as s:
            return s.get(Schedule, schedule_id)

    def add_schedule(self, **values: Any) -> Schedule:
        with self._session() as s:
            schedule = Schedule(**values)
            s.add(schedule)
        return schedule

    def update_schedule(self, schedule_id: int, **changes: Any) -> None:
        with self._session() as s:
            s.execute(update(Schedule).where(Schedule.id == schedule_id).values(**changes))

    def delete_schedule(self, schedule_id: int) -> None:
        with self._session() as s:
            s.execute(delete(Schedule).where(Schedule.id == schedule_id))

    def next_scheduled(self) -> tuple[Schedule, datetime] | None:
        with self._session() as s:
            row = s.scalar(select(Schedule).where(Schedule.enabled, Schedule.next_run_at.is_not(None))
                           .order_by(Schedule.next_run_at).limit(1))
            return (row, row.next_run_at) if row else None  # type: ignore[return-value]
