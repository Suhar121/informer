import json

import pytest
from pywebpush import WebPushException
from sqlmodel import select

from app import push
from app.models import PushSubscription


class Resp:
    def __init__(self, status):
        self.status_code = status


@pytest.fixture
def keys(tmp_path, monkeypatch):
    monkeypatch.setattr(push, "KEY_DIR", tmp_path)
    return tmp_path


def add_subs(session, n=2):
    for i in range(n):
        session.add(PushSubscription(endpoint=f"https://push.example/{i}", p256dh="p", auth="a"))
    session.commit()


def test_vapid_generated_once(keys):
    p1, k1 = push.load_or_create_vapid(keys)
    p2, k2 = push.load_or_create_vapid(keys)
    assert p1 == p2 and k1 == k2 and len(k1) > 80


def test_sends_to_all_subscriptions(session, keys, monkeypatch):
    sent = []
    monkeypatch.setattr(push, "webpush", lambda **kw: sent.append(kw))
    add_subs(session)
    push.send_ring_push(7, "Gym")
    assert len(sent) == 2
    data = json.loads(sent[0]["data"])
    assert data == {"call_id": 7, "title": "Nova is calling", "body": "Gym"}
    assert sent[0]["ttl"] == 60
    assert sent[0]["vapid_claims"]["sub"] == "mailto:admin@localhost"


def test_gone_subscription_removed(session, keys, monkeypatch):
    def fake(**kw):
        if kw["subscription_info"]["endpoint"].endswith("/0"):
            raise WebPushException("gone", response=Resp(410))

    monkeypatch.setattr(push, "webpush", fake)
    add_subs(session)
    push.send_ring_push(1, None)
    session.expire_all()
    assert [s.endpoint for s in session.exec(select(PushSubscription)).all()] == ["https://push.example/1"]


def test_other_errors_swallowed(session, keys, monkeypatch):
    def fake(**kw):
        raise WebPushException("boom", response=Resp(500))

    monkeypatch.setattr(push, "webpush", fake)
    add_subs(session, 1)
    push.send_ring_push(1, None)  # must not raise
    assert len(session.exec(select(PushSubscription)).all()) == 1


def test_subscribe_upserts(client, keys):
    body = {"endpoint": "https://push.example/x", "keys": {"p256dh": "p", "auth": "a"}}
    assert client.post("/api/push/subscribe", json=body).status_code == 200
    body["keys"]["auth"] = "b"
    client.post("/api/push/subscribe", json=body)
    assert len(client.get("/api/push/key").json()["key"]) > 80
