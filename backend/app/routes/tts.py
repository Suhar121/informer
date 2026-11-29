from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlmodel import Session

from ..db import get_session
from ..settings_repo import get_settings
from ..languages import LANGUAGES
from ..tts import TTSError, deepgram_speak, deepgram_voices

router = APIRouter(prefix="/api")


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.get("/languages")
def languages():
    return [{"code": c, "name": n} for c, n in LANGUAGES.items()]


@router.get("/tts/voices")
async def voices(language: Optional[str] = None, session: Session = Depends(get_session)):
    s = get_settings(session)
    return {"deepgram": await deepgram_voices(s.deepgram_api_key, language or s.language)}


@router.post("/tts")
async def speak(body: SpeakIn, session: Session = Depends(get_session)):
    s = get_settings(session)
    try:
        audio = await deepgram_speak(s.deepgram_api_key, s.deepgram_voice, body.text)
    except TTSError as e:
        return JSONResponse(status_code=502, content={"error": str(e)})
    return Response(content=audio, media_type="audio/mpeg")
