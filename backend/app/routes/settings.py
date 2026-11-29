from fastapi import APIRouter, Depends
from sqlmodel import Session

from .. import scheduler
from ..db import get_session
from ..llm import PROVIDER_PRESETS, LLMError, client_from_settings
from ..models import SettingsPatch
from ..settings_repo import get_settings, public_settings, update_settings

router = APIRouter(prefix="/api")


@router.get("/settings")
def read_settings(session: Session = Depends(get_session)):
    return public_settings(get_settings(session))


@router.put("/settings")
def write_settings(patch: SettingsPatch, session: Session = Depends(get_session)):
    before_tz = get_settings(session).timezone
    s = update_settings(session, patch.model_dump(exclude_unset=True))
    if s.timezone != before_tz:
        scheduler.reschedule_all()
    return public_settings(s)


@router.get("/providers")
def providers():
    return PROVIDER_PRESETS


@router.post("/settings/test")
async def test_llm(session: Session = Depends(get_session)):
    try:
        client = client_from_settings(get_settings(session))
        reply = await client.complete("You are a helpful assistant.", [{"role": "user", "content": "Say hi in five words."}])
        return {"ok": True, "reply": reply}
    except LLMError as e:
        return {"ok": False, "error": str(e)}
