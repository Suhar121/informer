"""Call state machine.

ringing -> active (accept) -> ended (hang up)
ringing -> missed (timeout) | declined (decline)
User-initiated calls start as active.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import update
from sqlmodel import Session

from .models import Call, Task


class CallConflict(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


def get(session: Session, call_id: int) -> Optional[Call]:
    return session.get(Call, call_id)


def _transition(session: Session, call_id: int, from_status: str, **values) -> Call:
    """Atomic compare-and-set so two tabs can't both accept."""
    result = session.exec(
        update(Call).where(Call.id == call_id, Call.status == from_status).values(**values)
    )
    session.commit()
    call = session.get(Call, call_id)
    if call is None:
        raise CallConflict("not_found")
    session.refresh(call)
    if result.rowcount != 1:
        raise CallConflict(call.status)
    return call


def start_ringing(session: Session, task_id: Optional[int], retry_of: Optional[int], now: datetime) -> Call:
    call = Call(task_id=task_id, retry_of=retry_of, status="ringing", created_at=now)
    session.add(call)
    session.commit()
    session.refresh(call)
    return call


def start_user_call(session: Session, now: datetime) -> Call:
    call = Call(status="active", created_at=now, answered_at=now)
    session.add(call)
    session.commit()
    session.refresh(call)
    return call


def accept(session: Session, call_id: int, now: datetime) -> Call:
    return _transition(session, call_id, "ringing", status="active", answered_at=now)


def decline(session: Session, call_id: int, now: datetime) -> Call:
    return _transition(session, call_id, "ringing", status="declined", ended_at=now)


def timeout(session: Session, call_id: int, now: datetime) -> Optional[Call]:
    try:
        return _transition(session, call_id, "ringing", status="missed", missed_reason="no_answer", ended_at=now)
    except CallConflict:
        return None


def hang_up(session: Session, call_id: int, now: datetime) -> Call:
    return _transition(session, call_id, "active", status="ended", ended_at=now)


def call_out(session: Session, call: Call) -> dict:
    d = call.model_dump()
    task = session.get(Task, call.task_id) if call.task_id else None
    d["task_title"] = task.title if task else None
    return d
