"""Tests pinning the final-review findings."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from sqlmodel import select

from app import hub as hub_mod
from app import push, scheduler
from app.db import utcnow
from app.llm import AnthropicClient, LLMError, OpenAICompatClient
from app.models import Call, Message, Task


class Recorder:
    def __init__(self):
        self.events = []

    async def broadcast(self, event):
        self.events.append(event)


@pytest.fixture
def sched(app, monkeypatch):
    monkeypatch.setattr(hub_mod, "hub", Recorder())
    s = scheduler.init(start=False)
    yield s
    scheduler.shutdown()


def add_task(session, **kw):
    t = Task(**{"title": "Gym", "instruction": "go", "repeat": "daily", "time": "18:00", **kw})
    session.add(t)
    session.commit()
    session.refresh(t)
    return t


# Important #2: a stalled/failing push must not stop the timeout from being scheduled
async def test_timeout_scheduled_even_if_push_fails(sched, session, monkeypatch):
    order = []

    def bad_push(call_id, title):
        order.append("push")
        raise RuntimeError("push service hung")

    real = scheduler.schedule_timeout
    monkeypatch.setattr(push, "send_ring_push", bad_push)
    monkeypatch.setattr(scheduler, "schedule_timeout", lambda cid: (order.append("timeout"), real(cid)))
    t = add_task(session)
    cid = await scheduler.fire_task(t.id)
    assert f"timeout-{cid}" in [j.id for j in sched.get_jobs()]
    assert order == ["timeout", "push"]


def test_webpush_has_timeout(session, tmp_path, monkeypatch):
    from app.models import PushSubscription

    monkeypatch.setattr(push, "KEY_DIR", tmp_path)
    sent = []
    monkeypatch.setattr(push, "webpush", lambda **kw: sent.append(kw))
    session.add(PushSubscription(endpoint="https://p/1", p256dh="p", auth="a"))
    session.commit()
    push.send_ring_push(1, "x")
    assert sent[0]["timeout"] == 10


# Important #3: late jobs are not dropped silently
def test_misfire_grace_matches_catch_up_window(sched):
    assert sched._job_defaults["misfire_grace_time"] == int(scheduler.CATCH_UP_WINDOW.total_seconds())


async def test_missed_task_job_records_missed_call(sched, session):
    t = add_task(session)
    due = utcnow() - timedelta(hours=1)
    await scheduler.handle_missed_job(f"task-{t.id}", [t.id], due)
    calls = session.exec(select(Call)).all()
    assert [(c.status, c.missed_reason) for c in calls] == [("missed", "app_off")]


async def test_missed_timeout_job_still_times_out(sched, session, monkeypatch):
    monkeypatch.setattr(push, "send_ring_push", lambda *a: None)
    t = add_task(session)
    cid = await scheduler.fire_task(t.id)
    await scheduler.handle_missed_job(f"timeout-{cid}", [cid], utcnow())
    session.expire_all()
    assert session.get(Call, cid).status == "missed"
    assert f"retry-{cid}" in [j.id for j in sched.get_jobs()]


# Important #4 + minor #2: stale calls are cleaned up at startup
def test_cleanup_stale_calls(session):
    base = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
    active = Call(status="active", created_at=base, answered_at=base)
    ringing = Call(status="ringing", created_at=base)
    session.add_all([active, ringing])
    session.commit()
    session.add(Message(call_id=active.id, role="user", content="hi", created_at=base + timedelta(minutes=3)))
    session.commit()
    scheduler.cleanup_stale_calls(base + timedelta(hours=2))
    session.expire_all()
    a, r = session.get(Call, active.id), session.get(Call, ringing.id)
    assert a.status == "ended" and a.ended_at == base + timedelta(minutes=3)
    assert r.status == "missed" and r.missed_reason == "no_answer"


# Re-graded minor #5: invalid timezones are rejected
def test_invalid_timezone_rejected(client):
    assert client.put("/api/settings", json={"timezone": "Mars/Base"}).status_code == 422
    assert client.put("/api/settings", json={"timezone": "Asia/Kolkata"}).status_code == 200


# Re-graded minor #6: empty model replies are errors, not stored turns
@respx.mock
async def test_empty_reply_is_error():
    respx.post("https://x/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "  "}}]})
    )
    with pytest.raises(LLMError):
        await OpenAICompatClient("https://x/v1", "k", "m").complete("s", [{"role": "user", "content": "hi"}])


# Re-graded minor #7: Anthropic conversations always start with a user turn
@respx.mock
async def test_anthropic_first_turn_is_user():
    import json

    route = respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}]})
    )
    msgs = [{"role": "assistant", "content": "Hey, gym time!"}, {"role": "user", "content": "ok"}]
    await AnthropicClient("k", "m").complete("s", msgs)
    sent = json.loads(route.calls.last.request.content)["messages"]
    assert sent[0]["role"] == "user"
    assert sent[1:] == msgs


# Declined-to-judge ruling: other websites can't open the event socket
def test_ws_rejects_foreign_origin(client):
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect("/ws", headers={"origin": "http://localhost:5173"}):
        pass
    # Opened from another device on the LAN: page origin matches the server's Host
    with client.websocket_connect("/ws", headers={"origin": "http://192.168.1.20:8000", "host": "192.168.1.20:8000"}):
        pass
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "http://192.168.1.99:8000", "host": "192.168.1.20:8000"}) as ws:
            ws.receive_text()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_text()
