import json

import httpx
import pytest
import respx
from sqlmodel import select

from app import calls
from app import hub as hub_mod
from app.db import utcnow
from app.llm import AnthropicClient, LLMError, OpenAICompatClient
from app.models import Message
from app.routes.chat import get_llm_client

MSGS = [{"role": "user", "content": "hi"}]


def sse(*events: str) -> bytes:
    return "".join(f"data: {e}\n\n" for e in events).encode()


async def collect(gen):
    return [x async for x in gen]


# ---------- clients ----------

@respx.mock
async def test_openai_stream_parses_sse():
    chunk = lambda t: json.dumps({"choices": [{"delta": {"content": t}}]})
    route = respx.post("https://x/v1/chat/completions").mock(
        return_value=httpx.Response(200, content=sse(chunk("Hel"), chunk("lo"), json.dumps({"choices": [{"delta": {}}]}), "[DONE]"),
                                    headers={"content-type": "text/event-stream"})
    )
    out = await collect(OpenAICompatClient("https://x/v1", "k", "m").stream("s", MSGS))
    assert out == ["Hel", "lo"]
    assert json.loads(route.calls.last.request.content)["stream"] is True


@respx.mock
async def test_anthropic_stream_parses_events():
    body = (
        'event: message_start\ndata: {"type":"message_start"}\n\n'
        'event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Hey "}}\n\n'
        'event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"you"}}\n\n'
        'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    ).encode()
    route = respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})
    )
    assert await collect(AnthropicClient("k", "m").stream("s", MSGS)) == ["Hey ", "you"]
    assert json.loads(route.calls.last.request.content)["stream"] is True


@respx.mock
async def test_stream_http_error_raises():
    respx.post("https://x/v1/chat/completions").mock(return_value=httpx.Response(401, json={"error": {"message": "bad"}}))
    with pytest.raises(LLMError, match="401"):
        await collect(OpenAICompatClient("https://x/v1", "k", "m").stream("s", MSGS))


@respx.mock
async def test_stream_empty_is_error():
    respx.post("https://x/v1/chat/completions").mock(return_value=httpx.Response(200, content=sse("[DONE]")))
    with pytest.raises(LLMError):
        await collect(OpenAICompatClient("https://x/v1", "k", "m").stream("s", MSGS))


# ---------- routes ----------

class StreamFake:
    def __init__(self, parts=("Hel", "lo."), error=None):
        self.parts, self.error, self.seen = parts, error, []

    async def complete(self, system, messages):
        return "".join(self.parts)

    async def stream(self, system, messages):
        self.seen.append(messages)
        for p in self.parts:
            yield p
        if self.error:
            raise self.error


class Recorder:
    async def broadcast(self, event):
        pass


@pytest.fixture
def use(app, monkeypatch):
    monkeypatch.setattr(hub_mod, "hub", Recorder())

    def _use(fake):
        app.dependency_overrides[get_llm_client] = lambda: fake
        return fake

    yield _use
    app.dependency_overrides.clear()


def lines(resp):
    return [json.loads(l) for l in resp.text.splitlines() if l.strip()]


def test_chat_stream_route(client, session, use):
    use(StreamFake())
    r = client.post("/api/chat/stream", json={"text": "hi"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    assert lines(r) == [{"delta": "Hel"}, {"delta": "lo."}, {"done": True, "text": "Hello."}]
    stored = session.exec(select(Message)).all()
    assert [(m.role, m.content) for m in stored] == [("user", "hi"), ("assistant", "Hello.")]


def test_stream_error_line_keeps_user_message(client, session, use):
    use(StreamFake(parts=(), error=LLMError("down")))
    r = client.post("/api/chat/stream", json={"text": "hi"})
    assert lines(r) == [{"error": "down"}]
    assert [m.role for m in session.exec(select(Message)).all()] == ["user"]


def test_partial_stream_then_error_stores_partial(client, session, use):
    use(StreamFake(parts=("Half a ",), error=LLMError("cut off")))
    r = client.post("/api/chat/stream", json={"text": "hi"})
    assert lines(r)[-1] == {"error": "cut off"}
    assert [m.content for m in session.exec(select(Message)).all()] == ["hi", "Half a"]


def test_call_message_stream(client, session, use):
    use(StreamFake(parts=("Sure", "!")))
    c = calls.start_user_call(session, utcnow())
    r = client.post(f"/api/calls/{c.id}/message/stream", json={"text": "go"})
    assert lines(r)[-1] == {"done": True, "text": "Sure!"}
    msgs = session.exec(select(Message).where(Message.call_id == c.id)).all()
    assert [m.content for m in msgs] == ["go", "Sure!"]


def test_call_message_stream_requires_active(client, session, use):
    use(StreamFake())
    c = calls.start_user_call(session, utcnow())
    calls.hang_up(session, c.id, utcnow())
    assert client.post(f"/api/calls/{c.id}/message/stream", json={"text": "go"}).status_code == 409


def test_deferred_accept_then_opening_stream(client, session, use):
    fake = use(StreamFake(parts=("Gym ", "time!")))
    c = calls.start_ringing(session, None, None, utcnow())
    r = client.post(f"/api/calls/{c.id}/accept?defer_opening=1")
    assert r.json()["opening"] is None and r.json()["call"]["status"] == "active"
    r = client.post(f"/api/calls/{c.id}/opening/stream")
    assert lines(r)[-1] == {"done": True, "text": "Gym time!"}
    assert "(The user just called you" in fake.seen[0][-1]["content"] or "(The call just connected" in fake.seen[0][-1]["content"]
    msgs = session.exec(select(Message).where(Message.call_id == c.id)).all()
    assert [(m.role, m.content) for m in msgs] == [("assistant", "Gym time!")]


def test_deferred_user_call(client, use):
    use(StreamFake())
    r = client.post("/api/calls?defer_opening=1")
    assert r.json()["opening"] is None and r.json()["call"]["status"] == "active"
