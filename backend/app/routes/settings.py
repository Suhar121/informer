from fastapi import APIRouter, Depends
from sqlmodel import Session

from .. import scheduler
from ..db import get_session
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
