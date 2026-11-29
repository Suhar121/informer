"""The agent: its system prompt, its memory, and how it answers."""

from datetime import datetime, timezone
from typing import AsyncIterator, Optional
from zoneinfo import ZoneInfo

from sqlmodel import Session, col, select

from . import db
from .db import utcnow
from .languages import is_english, language_name
from .llm import LLMClient, LLMError, client_from_settings
from .models import Call, Message, Settings, Task
from .settings_repo import get_settings

HISTORY_LIMIT = 30
NUDGE_TASK = "(The call just connected. Open the conversation according to your task.)"
NUDGE_USER = "(The user just called you. Greet them briefly.)"


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


def build_system_prompt(s: Settings, now: datetime, task: Optional[Task]) -> str:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local = now.astimezone(_zone(s.timezone))
    parts = [f"Your name is {s.agent_name}.", s.persona.strip()]
    if s.user_name.strip():
        parts.append(f"You are talking with {s.user_name.strip()}.")
    parts.append(f"It is now {local:%A, %d %B %Y, %H:%M} ({s.timezone}).")
    if task is not None:
        parts.append(
            f"You are calling the user for the scheduled task '{task.title}'. "
            f"Instruction: {task.instruction.strip() or task.title}"
        )
    if not is_english(s.language):
        name = language_name(s.language)
        parts.append(f"Always reply in {name}, in natural conversational {name}, even if earlier messages were in another language.")
    parts.append("Your replies are spoken aloud: no markdown, no lists, no emojis.")
    return "\n".join(p for p in parts if p)


def _as_dict(m: Message) -> dict[str, str]:
    return {"role": m.role, "content": m.content}


def history_for(session: Session, call_id: Optional[int]) -> list[dict[str, str]]:
    q = select(Message)
    if call_id is not None:
        q = q.where((Message.call_id != call_id) | (col(Message.call_id).is_(None)))
    recent = session.exec(q.order_by(col(Message.created_at).desc(), col(Message.id).desc()).limit(HISTORY_LIMIT)).all()
    out = [_as_dict(m) for m in reversed(recent)]
    if call_id is not None:
        current = session.exec(
            select(Message).where(Message.call_id == call_id).order_by(Message.created_at, Message.id)
        ).all()
        out += [_as_dict(m) for m in current]
    return out


def _task_for_call(session: Session, call_id: Optional[int]) -> Optional[Task]:
    if call_id is None:
        return None
    call = session.get(Call, call_id)
    return session.get(Task, call.task_id) if call and call.task_id else None


def _store(session: Session, call_id: Optional[int], role: str, content: str) -> None:
    session.add(Message(call_id=call_id, role=role, content=content, created_at=utcnow()))
    session.commit()


async def agent_reply(session: Session, user_text: str, call_id: Optional[int], client: Optional[LLMClient] = None) -> str:
    s = get_settings(session)
    _store(session, call_id, "user", user_text)
    client = client or client_from_settings(s)
    system = build_system_prompt(s, utcnow(), _task_for_call(session, call_id))
    reply = await client.complete(system, history_for(session, call_id))
    _store(session, call_id, "assistant", reply)
    return reply


async def _stream_and_store(client: LLMClient, system: str, msgs: list[dict], call_id: Optional[int]) -> AsyncIterator[dict]:
    parts: list[str] = []
    try:
        async for piece in client.stream(system, msgs):
            parts.append(piece)
            yield {"delta": piece}
    except LLMError as e:
        partial = "".join(parts).strip()
        if partial:  # keep what the user already heard
            with db.session_scope() as s:
                _store(s, call_id, "assistant", partial)
        yield {"error": str(e)}
        return
    text = "".join(parts).strip()
    with db.session_scope() as s:
        _store(s, call_id, "assistant", text)
    yield {"done": True, "text": text}


async def stream_reply(user_text: str, call_id: Optional[int], client: Optional[LLMClient] = None) -> AsyncIterator[dict]:
    """Streaming agent_reply: yields {"delta"}… then {"done", "text"} or {"error"}. Uses its own DB session."""
    try:
        with db.session_scope() as s:
            settings = get_settings(s)
            _store(s, call_id, "user", user_text)
            client = client or client_from_settings(settings)
            system = build_system_prompt(settings, utcnow(), _task_for_call(s, call_id))
            msgs = history_for(s, call_id)
    except LLMError as e:
        yield {"error": str(e)}
        return
    async for ev in _stream_and_store(client, system, msgs, call_id):
        yield ev


async def stream_opening(call_id: int, client: Optional[LLMClient] = None) -> AsyncIterator[dict]:
    try:
        with db.session_scope() as s:
            settings = get_settings(s)
            client = client or client_from_settings(settings)
            task = _task_for_call(s, call_id)
            system = build_system_prompt(settings, utcnow(), task)
            nudge = NUDGE_TASK if task is not None else NUDGE_USER
            msgs = history_for(s, call_id) + [{"role": "user", "content": nudge}]
    except LLMError as e:
        yield {"error": str(e)}
        return
    async for ev in _stream_and_store(client, system, msgs, call_id):
        yield ev


async def agent_opening(session: Session, call: Call, client: Optional[LLMClient] = None) -> str:
    s = get_settings(session)
    client = client or client_from_settings(s)
    task = _task_for_call(session, call.id)
    system = build_system_prompt(s, utcnow(), task)
    nudge = NUDGE_TASK if task is not None else NUDGE_USER
    reply = await client.complete(system, history_for(session, call.id) + [{"role": "user", "content": nudge}])
    _store(session, call.id, "assistant", reply)
    return reply
