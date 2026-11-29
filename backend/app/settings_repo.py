from sqlmodel import Session

from .models import Settings

MASK = "••••"


def mask_key(key: str) -> str:
    return "" if not key else MASK + key[-4:]


def get_settings(session: Session) -> Settings:
    s = session.get(Settings, 1)
    if s is None:
        s = Settings(id=1)
        session.add(s)
        session.commit()
        session.refresh(s)
    return s


def update_settings(session: Session, patch: dict) -> Settings:
    s = get_settings(session)
    key = patch.pop("api_key", None)
    if key and not key.startswith(MASK):
        s.api_key = key.strip()
    for k, v in patch.items():
        if v is not None and hasattr(s, k):
            setattr(s, k, v)
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


def public_settings(s: Settings) -> dict:
    d = s.model_dump()
    d["api_key"] = mask_key(s.api_key)
    d.pop("id", None)
    return d
