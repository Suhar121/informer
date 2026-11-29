"""When calls happen: task triggers, ring timeouts, the single retry, and
catching up on calls that came due while the app was off."""

import asyncio
import logging
from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from apscheduler.events import EVENT_JOB_MISSED
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from sqlmodel import select

from . import calls, db
from . import hub as hub_mod
from . import push
from .db import utcnow
from .models import Call, Message, Task
from .settings_repo import get_settings

log = logging.getLogger(__name__)

RING_SECONDS = 45
RETRY_AFTER = timedelta(minutes=5)
CATCH_UP_WINDOW = timedelta(minutes=15)
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

_sched: Optional[AsyncIOScheduler] = None


# ---------- lifecycle ----------

def init(start: bool = True) -> AsyncIOScheduler:
    global _sched
    # Same lateness window as startup catch-up: a job up to 15 min late still rings.
    grace = int(CATCH_UP_WINDOW.total_seconds())
    _sched = AsyncIOScheduler(job_defaults={"coalesce": True, "misfire_grace_time": grace, "max_instances": 3})
    _sched.add_listener(_on_missed_event, EVENT_JOB_MISSED)
    if start:
        _sched.start()
    return _sched


def _on_missed_event(event) -> None:
    """APScheduler gave up on a job (e.g. the PC slept past the grace window). Never drop it silently."""
    job = _sched.get_job(event.job_id) if _sched else None
    args = list(job.args) if job else []
    if not args:
        try:
            args = [int(event.job_id.split("-", 1)[1])]
        except (IndexError, ValueError):
            return
    try:
        asyncio.get_running_loop().create_task(handle_missed_job(event.job_id, args, event.scheduled_run_time))
    except RuntimeError:
        log.warning("missed job %s outside event loop", event.job_id)


async def handle_missed_job(job_id: str, args: list, scheduled: datetime) -> None:
    log.warning("job %s missed (was due %s)", job_id, scheduled)
    if job_id.startswith("task-"):
        task_id = args[0]
        with db.session_scope() as s:
            task = s.get(Task, task_id)
            if task is None or not task.enabled:
                return
            task.last_fired_at = scheduled
            s.add(task)
            s.add(Call(task_id=task_id, status="missed", missed_reason="app_off", created_at=scheduled, ended_at=scheduled))
            s.commit()
    elif job_id.startswith("timeout-"):
        await on_timeout(args[0])
    elif job_id.startswith("retry-"):
        await fire_task(*args)


def cleanup_stale_calls(now: datetime) -> None:
    """At startup nothing can still be ringing or in progress: close leftovers from a crash or a closed tab."""
    with db.session_scope() as s:
        for call in s.exec(select(Call).where(Call.status.in_(["ringing", "active"]))).all():  # type: ignore[attr-defined]
            if call.status == "ringing":
                call.status, call.missed_reason, call.ended_at = "missed", "no_answer", call.created_at
            else:
                last = s.exec(
                    select(Message).where(Message.call_id == call.id).order_by(Message.created_at.desc())  # type: ignore[attr-defined]
                ).first()
                call.status = "ended"
                call.ended_at = last.created_at if last else (call.answered_at or call.created_at)
            s.add(call)
        s.commit()


def shutdown() -> None:
    global _sched
    if _sched is not None and _sched.running:
        _sched.shutdown(wait=False)
    _sched = None


def _replace_job(job_id: str, func, trigger, args: list) -> None:
    if _sched is None:
        return
    _remove_job(job_id)
    _sched.add_job(func, trigger, args=args, id=job_id)


def _remove_job(job_id: str) -> None:
    if _sched is not None and _sched.get_job(job_id) is not None:
        _sched.remove_job(job_id)


def _tz_name() -> str:
    with db.session_scope() as s:
        name = get_settings(s).timezone
    try:
        ZoneInfo(name)
        return name
    except Exception:
        return "UTC"


# ---------- triggers ----------

def trigger_for(task: Task, tz: str) -> BaseTrigger:
    h, m = map(int, task.time.split(":"))
    zone = ZoneInfo(tz)
    if task.repeat == "once":
        run = datetime.combine(date.fromisoformat(task.date), time(h, m), tzinfo=zone)
        return DateTrigger(run_date=run, timezone=zone)
    if task.repeat == "weekdays":
        return CronTrigger(day_of_week="mon-fri", hour=h, minute=m, timezone=zone)
    if task.repeat == "weekly":
        days = ",".join(DAY_NAMES[int(d)] for d in task.days.split(",") if d.strip())
        return CronTrigger(day_of_week=days, hour=h, minute=m, timezone=zone)
    return CronTrigger(hour=h, minute=m, timezone=zone)


def next_due_after(task: Task, tz: str, after: datetime) -> Optional[datetime]:
    """First fire time strictly after `after`."""
    if after.tzinfo is None:
        after = after.replace(tzinfo=ZoneInfo("UTC"))
    nxt = trigger_for(task, tz).get_next_fire_time(None, after + timedelta(seconds=1))
    if nxt is None or nxt <= after:
        return None
    return nxt


# ---------- task jobs ----------

def on_task_saved(task: Task) -> None:
    job_id = f"task-{task.id}"
    if not task.enabled:
        _remove_job(job_id)
        return
    tz = _tz_name()
    if task.repeat == "once" and next_due_after(task, tz, utcnow()) is None:
        _remove_job(job_id)
        return
    _replace_job(job_id, fire_task, trigger_for(task, tz), [task.id])


def on_task_deleted(task_id: int) -> None:
    _remove_job(f"task-{task_id}")
    if _sched is None:
        return
    for job in _sched.get_jobs():
        if job.id.startswith("retry-") and job.args and job.args[0] == task_id:
            _sched.remove_job(job.id)


def reschedule_all() -> None:
    with db.session_scope() as s:
        tasks = s.exec(select(Task)).all()
    for t in tasks:
        on_task_saved(t)


# ---------- ringing ----------

async def fire_task(task_id: int, retry_of: Optional[int] = None) -> Optional[int]:
    with db.session_scope() as s:
        task = s.get(Task, task_id)
        if task is None or not task.enabled:
            return None
        now = utcnow()
        if retry_of is None:
            task.last_fired_at = now
            s.add(task)
            s.commit()
        call = calls.start_ringing(s, task_id, retry_of, now)
        payload = calls.call_out(s, call)
        call_id, title = call.id, task.title
    schedule_timeout(call_id)  # first, so a stalled push can never leave the call ringing forever
    await hub_mod.hub.broadcast({"type": "ring", "call": payload})
    try:
        await asyncio.to_thread(push.send_ring_push, call_id, title)
    except Exception:
        log.exception("push failed")
    return call_id


def schedule_timeout(call_id: int) -> None:
    run = utcnow() + timedelta(seconds=RING_SECONDS)
    _replace_job(f"timeout-{call_id}", on_timeout, DateTrigger(run_date=run), [call_id])


async def on_timeout(call_id: int) -> None:
    _remove_job(f"timeout-{call_id}")
    with db.session_scope() as s:
        call = calls.timeout(s, call_id, utcnow())
        if call is None:
            return
        task_id, is_retry = call.task_id, call.retry_of is not None
    await hub_mod.hub.broadcast({"type": "missed", "call_id": call_id})
    if task_id is not None and not is_retry:
        run = utcnow() + RETRY_AFTER
        _replace_job(f"retry-{call_id}", fire_task, DateTrigger(run_date=run), [task_id, call_id])


# ---------- startup catch-up ----------

async def catch_up(now: datetime) -> None:
    tz = _tz_name()
    with db.session_scope() as s:
        tasks = s.exec(select(Task).where(Task.enabled == True)).all()  # noqa: E712
        due_list: list[tuple[int, datetime]] = []
        for t in tasks:
            start = t.last_fired_at or t.created_at
            latest, nxt, guard = None, next_due_after(t, tz, start), 0
            while nxt is not None and nxt <= now and guard < 5000:
                latest, nxt, guard = nxt, next_due_after(t, tz, nxt), guard + 1
            if latest is not None:
                due_list.append((t.id, latest))
        to_ring = []
        for task_id, due in due_list:
            if now - due <= CATCH_UP_WINDOW:
                to_ring.append(task_id)
            else:
                task = s.get(Task, task_id)
                task.last_fired_at = due
                s.add(task)
                s.add(Call(task_id=task_id, status="missed", missed_reason="app_off", created_at=due, ended_at=due))
                s.commit()
    for task_id in to_ring:
        await fire_task(task_id)
