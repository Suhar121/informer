import pytest

from app import calls, hub as hub_mod
from app.db import utcnow
from app.llm import LLMError
from app.routes.chat import get_llm_client


class FakeClient:
    def __init__(self, reply="hi", error=None):
        self.reply, self.error = reply, error

    async def complete(self, system, messages):
        if self.error:
            raise self.error
        return self.reply


class Recorder:
    def __init__(self):
        self.events = []

    async def broadcast(self, event):
        self.events.append(event)


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(hub_mod, "hub", r)
    return r


@pytest.fixture
def fake_llm(app):
    app.dependency_overrides[get_llm_client] = lambda: FakeClient("Hello there")
    yield
    app.dependency_overrides.clear()


def test_accept_once_only(session):
    c = calls.start_ringing(session, None, None, utcnow())
    assert calls.accept(session, c.id, utcnow()).status == "active"
    with pytest.raises(calls.CallConflict):
        calls.accept(session, c.id, utcnow())


def test_accept_after_timeout_conflicts(session, client, rec, fake_llm):
    c = calls.start_ringing(session, None, None, utcnow())
    assert calls.timeout(session, c.id, utcnow()).status == "missed"
    with pytest.raises(calls.CallConflict):
        calls.accept(session, c.id, utcnow())
    r = client.post(f"/api/calls/{c.id}/accept")
    assert r.status_code == 409
    assert r.json() == {"error": "not_ringing", "status": "missed"}


def test_timeout_ignores_answered_call(session):
    c = calls.start_ringing(session, None, None, utcnow())
    calls.accept(session, c.id, utcnow())
    assert calls.timeout(session, c.id, utcnow()) is None
    session.expire_all()
    assert calls.get(session, c.id).status == "active"


def test_timeout_sets_reason(session):
    c = calls.start_ringing(session, None, None, utcnow())
    assert calls.timeout(session, c.id, utcnow()).missed_reason == "no_answer"


def test_message_requires_active(session, client, rec, fake_llm):
    c = calls.start_user_call(session, utcnow())
    calls.hang_up(session, c.id, utcnow())
    assert client.post(f"/api/calls/{c.id}/message", json={"text": "hi"}).status_code == 409


def test_accept_broadcasts_taken_and_returns_opening(session, client, rec, fake_llm):
    c = calls.start_ringing(session, None, None, utcnow())
    r = client.post(f"/api/calls/{c.id}/accept")
    assert r.status_code == 200
    assert r.json()["opening"] == "Hello there"
    assert r.json()["call"]["status"] == "active"
    assert {"type": "taken", "call_id": c.id} in rec.events


def test_accept_with_llm_down_keeps_call_open(app, session, client, rec):
    app.dependency_overrides[get_llm_client] = lambda: FakeClient(error=LLMError("down"))
    c = calls.start_ringing(session, None, None, utcnow())
    r = client.post(f"/api/calls/{c.id}/accept")
    assert r.status_code == 200
    assert r.json()["opening"] is None and r.json()["error"] == "down"
    assert r.json()["call"]["status"] == "active"
    app.dependency_overrides.clear()


def test_user_call_flow_and_history(session, client, rec, fake_llm):
    r = client.post("/api/calls")
    cid = r.json()["call"]["id"]
    assert r.json()["opening"] == "Hello there"
    assert client.post(f"/api/calls/{cid}/message", json={"text": "yo"}).json() == {"reply": "Hello there"}
    assert client.post(f"/api/calls/{cid}/hangup").json()["status"] == "ended"
    detail = client.get(f"/api/calls/{cid}").json()
    assert [m["role"] for m in detail["messages"]] == ["assistant", "user", "assistant"]
    assert client.get("/api/calls").json()[0]["id"] == cid
    assert {"type": "ended", "call_id": cid} in rec.events


def test_decline(session, client, rec):
    c = calls.start_ringing(session, None, None, utcnow())
    assert client.post(f"/api/calls/{c.id}/decline").json()["status"] == "declined"
