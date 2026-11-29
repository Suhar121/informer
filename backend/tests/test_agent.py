from datetime import datetime, timedelta, timezone

from sqlmodel import select

from app import agent
from app.llm import LLMError
from app.models import Call, Message, Settings, Task


class FakeClient:
    def __init__(self, reply="ok", error=None):
        self.reply, self.error, self.calls = reply, error, []

    async def complete(self, system, messages):
        self.calls.append((system, messages))
        if self.error:
            raise self.error
        return self.reply


def test_system_prompt_has_task_and_time():
    s = Settings(agent_name="Nova", user_name="Suhar", timezone="Asia/Karachi")
    task = Task(title="Gym", instruction="Push me to go", repeat="daily", time="18:00")
    now = datetime(2026, 11, 30, 13, 0, tzinfo=timezone.utc)  # Monday 18:00 in Karachi
    p = agent.build_system_prompt(s, now, task)
    for part in ("Nova", "Suhar", "Gym", "Push me to go", "Monday", "18:00"):
        assert part in p
    assert p.rstrip().endswith("no markdown, no lists, no emojis.")


def test_history_limit_30(session):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(40):
        session.add(Message(role="user", content=f"m{i}", created_at=base + timedelta(minutes=i)))
    session.commit()
    h = agent.history_for(session, None)
    assert len(h) == 30
    assert h[-1]["content"] == "m39" and h[0]["content"] == "m10"


def test_history_includes_whole_current_call(session):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    call = Call(status="active")
    session.add(call)
    session.commit()
    for i in range(35):
        session.add(Message(role="user", content=f"c{i}", created_at=base + timedelta(minutes=i)))
    for i in range(3):
        session.add(Message(call_id=call.id, role="user", content=f"x{i}", created_at=base + timedelta(hours=1, minutes=i)))
    session.commit()
    h = agent.history_for(session, call.id)
    assert [m["content"] for m in h[-3:]] == ["x0", "x1", "x2"]
    assert len(h) == 33


async def test_reply_stores_both_messages(session):
    fake = FakeClient("hello back")
    out = await agent.agent_reply(session, "hello", None, client=fake)
    assert out == "hello back"
    roles = [m.role for m in session.exec(select(Message)).all()]
    assert roles == ["user", "assistant"]


async def test_opening_nudge_not_stored(session):
    task = Task(title="Gym", instruction="Push me", repeat="daily", time="18:00")
    session.add(task)
    session.commit()
    call = Call(task_id=task.id, status="active")
    session.add(call)
    session.commit()
    fake = FakeClient("Time for the gym!")
    out = await agent.agent_opening(session, call, client=fake)
    assert out == "Time for the gym!"
    stored = session.exec(select(Message).where(Message.call_id == call.id)).all()
    assert [(m.role, m.content) for m in stored] == [("assistant", "Time for the gym!")]
    assert "call just connected" in fake.calls[0][1][-1]["content"]


def test_chat_route_llm_error_returns_502(app, client, session):
    from app.routes.chat import get_llm_client

    app.dependency_overrides[get_llm_client] = lambda: FakeClient(error=LLMError("boom"))
    r = client.post("/api/chat", json={"text": "hi"})
    assert r.status_code == 502
    assert r.json() == {"error": "boom"}
    msgs = session.exec(select(Message)).all()
    assert [(m.role, m.content) for m in msgs] == [("user", "hi")]
    app.dependency_overrides.clear()


def test_chat_route_lists_only_chat(app, client, session):
    from app.routes.chat import get_llm_client

    app.dependency_overrides[get_llm_client] = lambda: FakeClient("yo")
    session.add(Message(call_id=99, role="user", content="in a call"))
    session.commit()
    assert client.post("/api/chat", json={"text": "hi"}).json() == {"reply": "yo"}
    assert [m["content"] for m in client.get("/api/chat").json()] == ["hi", "yo"]
    app.dependency_overrides.clear()
