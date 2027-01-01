import threading
import time
from datetime import UTC, datetime, timedelta

import pytest

from ideaforge.core.events import JOB_UPDATED, EventBus
from ideaforge.core.jobs import JobRunner, UserFacingError
from ideaforge.database.models import Schedule
from ideaforge.scheduler.jobs import next_run


def wait_for(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


@pytest.fixture
def runner():
    bus = EventBus()
    runner = JobRunner(bus)
    runner.log = []
    bus.subscribe(JOB_UPDATED, runner.log.append)
    yield runner
    runner.shutdown()


def test_same_job_cannot_run_twice_at_once(runner):
    gate, runs = threading.Event(), []
    assert runner.submit("a", "A", lambda ctx: (runs.append(1), gate.wait(5)))
    assert not runner.submit("a", "A", lambda ctx: runs.append(2))
    assert runner.submit("b", "B", lambda ctx: runs.append(3))
    time.sleep(0.05)
    assert runs == [1]  # b waits its turn
    gate.set()
    wait_for(lambda: not runner.active())
    assert runs == [1, 3]
    assert runner.submit("a", "A", lambda ctx: None)


def test_job_outcomes(runner):
    def fail(ctx):
        raise UserFacingError("Do this instead.")
    runner.submit("f", "F", fail)
    runner.submit("z", "Z", lambda ctx: 1 / 0)
    runner.submit("ok", "OK", lambda ctx: 42)
    wait_for(lambda: not runner.active())
    final = {i.key: i for i in runner.log}
    assert (final["f"].state, final["f"].message) == ("failed", "Do this instead.")
    assert final["z"].state == "failed" and "ZeroDivisionError" in final["z"].message
    assert (final["ok"].state, final["ok"].result) == ("done", 42)


def test_cancel_running_and_waiting_jobs(runner):
    def slow(ctx):
        while True:
            ctx.check()
            time.sleep(0.01)
    ran = []
    runner.submit("slow", "S", slow)
    runner.submit("later", "L", lambda ctx: ran.append(1))
    runner.cancel("later")
    runner.cancel("slow")
    runner.cancel("unknown")
    wait_for(lambda: not runner.active())
    assert ran == [] and {i.key: i.state for i in runner.log} == {"slow": "cancelled", "later": "cancelled"}


def test_broken_listener_is_contained(runner):
    runner._bus.subscribe(JOB_UPDATED, lambda _: 1 / 0)
    runner.submit("x", "X", lambda ctx: None)
    wait_for(lambda: not runner.active())


# ---- schedule times ----

@pytest.fixture
def utc(monkeypatch):
    monkeypatch.setattr("ideaforge.scheduler.jobs.get_localzone", lambda: UTC)


def at(day, hour, minute=0):
    return datetime(2027, 1, day, hour, minute, tzinfo=UTC)  # 1 January 2027 is a Friday


def test_next_run_times(utc):
    daily = Schedule(frequency="daily", time_of_day="09:30", weekdays=[])
    assert next_run(daily, at(1, 8)) == at(1, 9, 30)
    assert next_run(daily, at(1, 9, 30)) == at(2, 9, 30)
    weekly = Schedule(frequency="weekly", time_of_day="07:00", weekdays=[0, 4])
    assert next_run(weekly, at(1, 8)) == at(4, 7)  # Monday
    assert next_run(weekly, at(4, 8)) == at(8, 7)  # Friday
    assert next_run(Schedule(frequency="custom", interval_hours=6), at(1, 8)) == at(1, 14)


class Clock:
    now = at(1, 8)

    def __call__(self):
        return self.now


@pytest.fixture
def sched(app, utc, cats):
    clock = Clock()
    app.scheduler._now = clock
    app.scheduler.clock = clock
    app.scheduler.base = dict(name="Morning", frequency="daily", time_of_day="09:00", mode="build",
                              category_ids=[cats["Agriculture"]], count=1)
    return app.scheduler


def settle(app):
    wait_for(lambda: not app.jobs.active())


def test_runs_on_time_once(app, sched):
    s = sched.add(**sched.base)
    sched.check_due()
    assert not app.jobs.active()
    sched.clock.now = at(1, 9)
    sched.check_due()
    sched.check_due()
    settle(app)
    after = app.repo.get_schedule(s.id)
    assert len(app.repo.recent_runs()) == 1
    assert (after.last_success_at, after.next_run_at, after.last_error) == (at(1, 9), at(2, 9), "")


@pytest.mark.parametrize("catch_up, runs", [(True, 1), (False, 0)])
def test_missed_runs_on_next_launch(app, sched, catch_up, runs):
    s = sched.add(**sched.base, catch_up=catch_up)
    sched.clock.now = at(5, 15)  # closed for four days
    sched.check_due()
    settle(app)
    assert len(app.repo.recent_runs()) == runs  # once, not once per missed day
    assert app.repo.get_schedule(s.id).next_run_at == at(6, 9)


def test_disabled_schedules_do_not_run(app, sched):
    s = sched.add(**sched.base)
    sched.set_enabled(s.id, False)
    assert app.repo.get_schedule(s.id).next_run_at is None
    sched.clock.now = at(3, 9)
    sched.check_due()
    settle(app)
    assert app.repo.recent_runs() == []
    sched.set_enabled(s.id, True)
    assert app.repo.get_schedule(s.id).next_run_at == at(4, 9)


def test_unavailable_ai_is_retried_later_then_given_up(app, sched, provider):
    provider.ready = False
    s = sched.add(**sched.base)
    when = at(1, 9)
    for attempt in range(1, 4):
        sched.clock.now = when
        sched.check_due()
        settle(app)
        row = app.repo.get_schedule(s.id)
        assert row.last_error == "Fake is offline." and row.retries == attempt
        assert row.next_run_at == when + timedelta(minutes=30)
        when = row.next_run_at
    sched.clock.now = when
    sched.check_due()
    settle(app)
    row = app.repo.get_schedule(s.id)
    assert (row.next_run_at, row.retries) == (at(2, 9), 0)
    provider.ready = True
    assert sched.run_now(s.id)
    settle(app)
    assert app.repo.get_schedule(s.id).last_error == ""


def test_schedule_validation(sched, cats):
    for bad in ({"name": " "}, {"frequency": "weekly", "weekdays": []}, {"category_ids": []}):
        with pytest.raises(UserFacingError):
            sched.add(**sched.base | bad)


def test_deleting_category_or_schedule_mid_way(app, sched):
    custom = app.ideas.add_category("Bees")
    s = sched.add(**sched.base | {"category_ids": [custom.id]})
    app.ideas.delete_category(custom.id)
    assert app.repo.get_schedule(s.id).category_ids == []
    sched.clock.now = at(1, 9)
    sched.check_due()
    settle(app)
    assert "category" in app.repo.get_schedule(s.id).last_error
    sched.delete(s.id)
    assert app.repo.schedules() == [] and not sched.run_now(s.id)


def test_background_timer_starts_and_stops(app, sched):
    sched.start()
    sched.stop()
    sched.stop()
