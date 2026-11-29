"""Premium text-to-speech. Keys stay on the backend; the browser only gets audio."""

import httpx

DEEPGRAM_URL = "https://api.deepgram.com/v1/speak"
MAX_CHARS = 2000  # Deepgram's per-request limit

DEEPGRAM_VOICES = [
    "aura-2-thalia-en", "aura-2-andromeda-en", "aura-2-helena-en", "aura-2-luna-en",
    "aura-2-apollo-en", "aura-2-arcas-en", "aura-2-orion-en", "aura-2-zeus-en",
]


class TTSError(Exception):
    pass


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
