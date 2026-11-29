from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from sqlmodel import Session, select

from .. import scheduler
from ..db import get_session
from ..models import Task, TaskIn
from ..settings_repo import get_settings

router = APIRouter(prefix="/api/tasks")


def user_tz(session: Session) -> ZoneInfo:
    try:
        return ZoneInfo(get_settings(session).timezone)
    except Exception:
        return ZoneInfo("UTC")


def _check_not_past(data: TaskIn, session: Session) -> None:
    if data.repeat != "once" or not data.enabled:
        return
    tz = user_tz(session)
    h, m = map(int, data.time.split(":"))
    when = datetime.combine(date.fromisoformat(data.date), time(h, m), tzinfo=tz)
    if when <= datetime.now(tz):
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body", "date"),
              "msg": "That time has already passed", "input": data.date}]
        )


@router.get("")
def list_tasks(session: Session = Depends(get_session)):
    tz = user_tz(session).key
    now = datetime.now(user_tz(session))
    out = []
    for t in session.exec(select(Task).order_by(Task.time)).all():
        nxt = scheduler.next_due_after(t, tz, now) if t.enabled else None
        out.append({**t.model_dump(), "next_run_at": nxt.isoformat() if nxt else None})
    return out


@router.post("", status_code=201)
def create_task(data: TaskIn, session: Session = Depends(get_session)):
    _check_not_past(data, session)
    task = Task(**data.model_dump())
    session.add(task)
    session.commit()
    session.refresh(task)
    scheduler.on_task_saved(task)
    return task


@router.put("/{task_id}")
def update_task(task_id: int, data: TaskIn, session: Session = Depends(get_session)):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    _check_not_past(data, session)
    for k, v in data.model_dump().items():
        setattr(task, k, v)
    session.add(task)
    session.commit()
    session.refresh(task)
    scheduler.on_task_saved(task)
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, session: Session = Depends(get_session)):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    session.delete(task)
    session.commit()
    scheduler.on_task_deleted(task_id)
    return Response(status_code=204)
