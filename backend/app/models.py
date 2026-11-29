import re
from datetime import date as date_cls
from datetime import datetime
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import field_validator, model_validator
from sqlmodel import Field, SQLModel

from .db import utcnow

Repeat = Literal["once", "daily", "weekdays", "weekly"]


class Settings(SQLModel, table=True):
    id: int = Field(default=1, primary_key=True)
    provider: str = "openai"
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    agent_name: str = "Nova"
    persona: str = (
        "You are a warm, upbeat personal assistant. "
        "Keep spoken replies short (1-3 sentences)."
    )
    user_name: str = ""
    timezone: str = "UTC"
    voice_name: str = ""
    voice_rate: float = 1.0
    voice_engine: str = "browser"  # browser | deepgram
    deepgram_api_key: str = ""
    deepgram_voice: str = "aura-2-thalia-en"
    language: str = "en-US"


class SettingsPatch(SQLModel):
    language: Optional[str] = None

    @field_validator("language")
    @classmethod
    def _lang(cls, v: Optional[str]) -> Optional[str]:
        from .languages import LANGUAGES

        if v is not None and v not in LANGUAGES:
            raise ValueError(f"unsupported language '{v}'")
        return v

    voice_engine: Optional[Literal["browser", "deepgram"]] = None
    deepgram_api_key: Optional[str] = None
    deepgram_voice: Optional[str] = None
    provider: Optional[str] = None
    base_url: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = None
    agent_name: Optional[str] = None
    persona: Optional[str] = None
    user_name: Optional[str] = None
    timezone: Optional[str] = None
    voice_name: Optional[str] = None
    voice_rate: Optional[float] = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        try:
            ZoneInfo(v)
        except Exception:
            raise ValueError(f"unknown timezone '{v}'")
        return v


class TaskIn(SQLModel):
    title: str = Field(min_length=1, max_length=200)
    instruction: str = ""
    repeat: Repeat
    time: str
    date: Optional[str] = None
    days: str = ""
    enabled: bool = True

    @field_validator("time")
    @classmethod
    def _time(cls, v: str) -> str:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", v or "")
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            raise ValueError("time must be HH:MM (24h)")
        return f"{int(m[1]):02d}:{m[2]}"

    @model_validator(mode="after")
    def _schedule(self):
        if self.repeat == "once":
            if not self.date:
                raise ValueError("a one-time task needs a date")
            try:
                date_cls.fromisoformat(self.date)
            except ValueError:
                raise ValueError("date must be YYYY-MM-DD")
        else:
            self.date = None
        if self.repeat == "weekly":
            parts = [p.strip() for p in self.days.split(",") if p.strip()]
            if not parts or any(not p.isdigit() or int(p) > 6 for p in parts):
                raise ValueError("pick at least one day for a weekly task")
            self.days = ",".join(str(d) for d in sorted({int(p) for p in parts}))
        else:
            self.days = ""
        return self


class Task(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    instruction: str = ""
    repeat: str  # once | daily | weekdays | weekly
    time: str  # HH:MM
    date: Optional[str] = None  # YYYY-MM-DD, once only
    days: str = ""  # "0,2,4" (Mon=0), weekly only
    enabled: bool = True
    last_fired_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utcnow)


class Call(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: Optional[int] = Field(default=None, index=True)
    retry_of: Optional[int] = None
    status: str = "ringing"  # ringing | active | ended | missed | declined
    missed_reason: Optional[str] = None  # no_answer | app_off
    created_at: datetime = Field(default_factory=utcnow)
    answered_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None


class Message(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    call_id: Optional[int] = Field(default=None, index=True)  # None = chat
    role: str  # user | assistant
    content: str
    created_at: datetime = Field(default_factory=utcnow)


class PushSubscription(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    endpoint: str = Field(unique=True)
    p256dh: str
    auth: str
