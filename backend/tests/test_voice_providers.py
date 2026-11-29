import json
import sqlite3

import httpx
import pytest
import respx

from app import db
from app.llm import OpenAICompatClient, client_from_settings
from app.models import Settings
from app.tts import TTSError, deepgram_speak


def test_nvidia_preset():
    c = client_from_settings(Settings(provider="nvidia", model="meta/llama-3.3-70b-instruct", api_key="nvapi-x"))
    assert isinstance(c, OpenAICompatClient)
    assert c.base_url == "https://integrate.api.nvidia.com/v1"


@respx.mock
async def test_deepgram_request_shape():
    route = respx.post("https://api.deepgram.com/v1/speak").mock(
        return_value=httpx.Response(200, content=b"MP3DATA", headers={"content-type": "audio/mpeg"})
    )
    audio = await deepgram_speak("dg-key", "aura-2-thalia-en", "Hello there.")
    assert audio == b"MP3DATA"
    req = route.calls.last.request
    assert req.headers["authorization"] == "Token dg-key"
    assert req.url.params["model"] == "aura-2-thalia-en"
    assert req.url.params["encoding"] == "mp3"
    assert json.loads(req.content) == {"text": "Hello there."}


@respx.mock
async def test_deepgram_error_raises():
    respx.post("https://api.deepgram.com/v1/speak").mock(
        return_value=httpx.Response(401, json={"err_msg": "Invalid credentials."})
    )
    with pytest.raises(TTSError, match="401"):
        await deepgram_speak("bad", "aura-2-thalia-en", "hi")


async def test_deepgram_needs_key():
    with pytest.raises(TTSError):
        await deepgram_speak("", "aura-2-thalia-en", "hi")


def test_tts_route_returns_audio(client, monkeypatch):
    from app.routes import tts as tts_routes

    async def fake(key, voice, text):
        assert (key, voice, text) == ("dg-key", "aura-2-orion-en", "Hi")
        return b"AUDIO"

    monkeypatch.setattr(tts_routes, "deepgram_speak", fake)
    client.put("/api/settings", json={"deepgram_api_key": "dg-key", "deepgram_voice": "aura-2-orion-en"})
    r = client.post("/api/tts", json={"text": "Hi"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/mpeg"
    assert r.content == b"AUDIO"


def test_tts_route_error_is_502(client, monkeypatch):
    from app.routes import tts as tts_routes

    async def fake(key, voice, text):
        raise TTSError("Deepgram returned 401")

    monkeypatch.setattr(tts_routes, "deepgram_speak", fake)
    r = client.post("/api/tts", json={"text": "Hi"})
    assert r.status_code == 502 and "401" in r.json()["error"]


def test_deepgram_key_masked_and_kept(client):
    client.put("/api/settings", json={"deepgram_api_key": "dg-secret-5678", "voice_engine": "deepgram"})
    s = client.get("/api/settings").json()
    assert s["deepgram_api_key"] == "••••5678" and s["voice_engine"] == "deepgram"
    client.put("/api/settings", json={"deepgram_api_key": "••••5678"})
    from app.settings_repo import get_settings

    with db.session_scope() as session:
        assert get_settings(session).deepgram_api_key == "dg-secret-5678"


def test_old_database_gets_new_columns(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE settings (id INTEGER PRIMARY KEY, provider VARCHAR, model VARCHAR)")
    con.execute("INSERT INTO settings (id, provider, model) VALUES (1, 'openai', 'gpt-4o-mini')")
    con.commit()
    con.close()
    db.init_db(f"sqlite:///{path}")
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(settings)")}
    assert {"deepgram_api_key", "voice_engine", "deepgram_voice", "agent_name"} <= cols
    from app.settings_repo import get_settings

    with db.session_scope() as session:
        s = get_settings(session)
        assert s.model == "gpt-4o-mini" and s.voice_engine == "browser" and s.agent_name == "Nova"
