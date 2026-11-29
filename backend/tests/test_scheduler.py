from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlmodel import select

from app import hub as hub_mod
from app import push, scheduler
from app.models import Call, Settings, Task


class Recorder:
    def __init__(self):
        self.events = []

    async def broadcast(self, event):
        self.events.append(event)


@pytest.fixture
def sched(app, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(hub_mod, "hub", rec)
    pushes = []
    monkeypatch.setattr(push, "send_ring_push", lambda call_id, title: pushes.append((call_id, title)))
    s = scheduler.init(start=False)
    s.rec, s.pushes = rec, pushes
    yield s
    scheduler.shutdown()


def add_task(session, **kw):
    t = Task(**{"title": "Gym", "instruction": "go", "repeat": "daily", "time": "18:00", **kw})
    session.add(t)
    session.commit()
    session.refresh(t)
    return t


def job_ids(s):
    return sorted(j.id for j in s.get_jobs())


def test_weekly_trigger_days():
    t = Task(title="x", repeat="weekly", time="09:00", days="0,2")
    tz = "Asia/Karachi"
    tuesday = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo(tz))
    nxt = scheduler.next_due_after(t, tz, tuesday)
    assert nxt.astimezone(ZoneInfo(tz)).strftime("%a %H:%M") == "Wed 09:00"


def test_weekdays_trigger_skips_weekend():
    t = Task(title="x", repeat="weekdays", time="07:00")
    friday_noon = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    assert scheduler.next_due_after(t, "UTC", friday_noon).strftime("%a") == "Mon"


async def test_fire_creates_ringing_call_and_timeout_job(sched, session):
    t = add_task(session)
    call_id = await scheduler.fire_task(t.id)
    call = session.get(Call, call_id)
    assert call.status == "ringing" and call.task_id == t.id
    assert f"timeout-{call_id}" in job_ids(sched)
    assert sched.rec.events[0]["type"] == "ring"
    assert sched.rec.events[0]["call"]["task_title"] == "Gym"
    assert sched.pushes == [(call_id, "Gym")]


async def test_timeout_schedules_single_retry(sched, session):
    t = add_task(session)
    first = await scheduler.fire_task(t.id)
    await scheduler.on_timeout(first)
    assert {"type": "missed", "call_id": first} in sched.rec.events
    assert f"retry-{first}" in job_ids(sched)
    retry = await scheduler.fire_task(t.id, retry_of=first)
    assert session.get(Call, retry).retry_of == first
    await scheduler.on_timeout(retry)
    assert f"retry-{retry}" not in job_ids(sched)


async def test_answered_call_gets_no_retry(sched, session):
    from app import calls
    from app.db import utcnow

    t = add_task(session)
    cid = await scheduler.fire_task(t.id)
    calls.accept(session, cid, utcnow())
    await scheduler.on_timeout(cid)
    assert f"retry-{cid}" not in job_ids(sched)


async def test_deleted_task_never_rings(sched, session):
    t = add_task(session)
    scheduler.on_task_saved(t)
    assert f"task-{t.id}" in job_ids(sched)
    first = await scheduler.fire_task(t.id)
    await scheduler.on_timeout(first)
    session.delete(t)
    session.commit()
    scheduler.on_task_deleted(t.id)
    assert job_ids(sched) == []
    assert await scheduler.fire_task(t.id) is None
    assert len(session.exec(select(Call)).all()) == 1


async def test_disabled_task_not_scheduled(sched, session):
    t = add_task(session, enabled=False)
    scheduler.on_task_saved(t)
    assert job_ids(sched) == []


async def test_edit_reschedules(sched, session):
    t = add_task(session, time="08:00")
    scheduler.on_task_saved(t)
    t.time = "09:30"
    session.add(t)
    session.commit()
    scheduler.on_task_saved(t)
    jobs = [j for j in sched.get_jobs() if j.id == f"task-{t.id}"]
    assert len(jobs) == 1
    assert str(jobs[0].trigger.fields[5]) == "9" and str(jobs[0].trigger.fields[6]) == "30"


async def test_catch_up_rings_recent_and_logs_old(sched, session):
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    created = now - timedelta(hours=6)
    recent = add_task(session, title="Recent", time="11:50", created_at=created)
    old = add_task(session, title="Old", time="10:00", created_at=created)
    later = add_task(session, title="Later", time="15:00", created_at=created)
    await scheduler.catch_up(now)
    rows = {c.task_id: c for c in session.exec(select(Call)).all()}
    assert rows[recent.id].status == "ringing"
    assert rows[old.id].status == "missed" and rows[old.id].missed_reason == "app_off"
    assert later.id not in rows
    session.expire_all()
    assert session.get(Task, old.id).last_fired_at is not None


async def test_catch_up_ignores_already_fired(sched, session):
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    add_task(session, time="11:50", created_at=now - timedelta(hours=6), last_fired_at=now - timedelta(minutes=10))
    await scheduler.catch_up(now)
    assert session.exec(select(Call)).all() == []
