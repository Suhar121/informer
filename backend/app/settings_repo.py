from sqlmodel import Session

from .models import Settings

MASK = "••••"
SECRET_FIELDS = ("api_key", "deepgram_api_key")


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
    for field in SECRET_FIELDS:
        key = patch.pop(field, None)
        # Empty or still-masked means "unchanged": the browser never sees the real key.
        if key and not key.startswith(MASK):
            setattr(s, field, key.strip())
    for k, v in patch.items():
        if v is not None and hasattr(s, k):
            setattr(s, k, v)
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


def public_settings(s: Settings) -> dict:
    d = s.model_dump()
    for field in SECRET_FIELDS:
        d[field] = mask_key(getattr(s, field))
    d.pop("id", None)
    return d
