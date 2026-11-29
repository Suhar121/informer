"""Premium text-to-speech. Keys stay on the backend; the browser only gets audio."""

import time

import httpx

DEEPGRAM_URL = "https://api.deepgram.com/v1/speak"
MAX_CHARS = 2000  # Deepgram's per-request limit

DEEPGRAM_VOICES = [
    "aura-2-thalia-en", "aura-2-andromeda-en", "aura-2-helena-en", "aura-2-luna-en",
    "aura-2-apollo-en", "aura-2-arcas-en", "aura-2-orion-en", "aura-2-zeus-en",
]


MODELS_URL = "https://api.deepgram.com/v1/models"
CACHE_SECONDS = 3600
_voice_cache: dict[str, tuple[float, list[dict]]] = {}


class TTSError(Exception):
    pass


async def _tts_models(api_key: str) -> list[dict]:
    """Deepgram's TTS model list (cached). Falls back to the built-in English voices."""
    hit = _voice_cache.get("models")
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        headers = {"Authorization": f"Token {api_key}"} if api_key else {}
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as http:
            resp = await http.get(MODELS_URL, headers=headers)
        resp.raise_for_status()
        models = [m for m in resp.json().get("tts", []) if m.get("canonical_name")]
    except (httpx.HTTPError, ValueError, AttributeError):
        return [{"canonical_name": v, "languages": ["en"]} for v in DEEPGRAM_VOICES]
    _voice_cache["models"] = (time.monotonic(), models)
    return models


async def deepgram_voices(api_key: str, language: str) -> list[str]:
    """Deepgram voices that speak `language` (matched on the base code, e.g. 'es' for 'es-ES')."""
    base = language.split("-")[0].lower()
    out = []
    for m in await _tts_models(api_key):
        langs = {str(l).split("-")[0].lower() for l in m.get("languages") or []}
        if base in langs:
            out.append(m["canonical_name"])
    return out


async def deepgram_speak(api_key: str, voice: str, text: str) -> bytes:
    if not api_key:
        raise TTSError("No Deepgram API key configured.")
    params = {"model": voice or DEEPGRAM_VOICES[0], "encoding": "mp3"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.post(DEEPGRAM_URL, params=params, json={"text": text[:MAX_CHARS]},
                                   headers={"Authorization": f"Token {api_key}"})
    except httpx.HTTPError as e:
        raise TTSError(f"Couldn't reach Deepgram ({e.__class__.__name__}).")
    if resp.status_code >= 400:
        try:
            msg = resp.json().get("err_msg") or resp.json().get("message") or resp.text[:200]
        except ValueError:
            msg = resp.text[:200]
        raise TTSError(f"Deepgram returned {resp.status_code}: {msg}")
    return resp.content
