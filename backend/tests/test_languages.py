from datetime import datetime, timezone

import httpx
import respx

from app import agent, tts
from app.models import Settings

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)


def test_default_language_is_english(client):
    assert client.get("/api/settings").json()["language"] == "en-US"


def test_prompt_uses_language():
    p = agent.build_system_prompt(Settings(language="hi-IN"), NOW, None)
    assert "Hindi" in p and "Always reply in Hindi" in p


def test_english_prompt_has_no_language_rule():
    assert "Always reply in" not in agent.build_system_prompt(Settings(language="en-US"), NOW, None)


def test_languages_endpoint(client):
    langs = client.get("/api/languages").json()
    codes = [l["code"] for l in langs]
    assert "en-US" in codes and "hi-IN" in codes and "ur-PK" in codes
    assert {"code": "hi-IN", "name": "Hindi"} in langs


def test_unknown_language_rejected(client):
    assert client.put("/api/settings", json={"language": "xx-YY"}).status_code == 422
    assert client.put("/api/settings", json={"language": "es-ES"}).status_code == 200


MODELS = {
    "stt": [],
    "tts": [
        {"canonical_name": "aura-2-thalia-en", "languages": ["en", "en-US"]},
        {"canonical_name": "aura-2-celeste-es", "languages": ["es", "es-CO"]},
        {"canonical_name": "aura-asteria-en", "languages": ["en"]},
    ],
}


@respx.mock
async def test_deepgram_voices_by_language():
    tts._voice_cache.clear()
    respx.get("https://api.deepgram.com/v1/models").mock(return_value=httpx.Response(200, json=MODELS))
    assert await tts.deepgram_voices("key", "es-ES") == ["aura-2-celeste-es"]
    assert await tts.deepgram_voices("key", "en-US") == ["aura-2-thalia-en", "aura-asteria-en"]
    assert await tts.deepgram_voices("key", "hi-IN") == []


@respx.mock
async def test_deepgram_voices_fallback_when_api_fails():
    tts._voice_cache.clear()
    respx.get("https://api.deepgram.com/v1/models").mock(return_value=httpx.Response(500))
    assert "aura-2-thalia-en" in await tts.deepgram_voices("key", "en-US")
    assert await tts.deepgram_voices("key", "fr-FR") == []


def test_voices_route_takes_language(client, monkeypatch):
    from app.routes import tts as tts_routes

    async def fake(key, lang):
        return [f"voice-for-{lang}"]

    monkeypatch.setattr(tts_routes, "deepgram_voices", fake)
    client.put("/api/settings", json={"language": "es-ES"})
    assert client.get("/api/tts/voices").json() == {"deepgram": ["voice-for-es-ES"]}
    assert client.get("/api/tts/voices?language=hi-IN").json() == {"deepgram": ["voice-for-hi-IN"]}
