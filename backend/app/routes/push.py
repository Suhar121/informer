import asyncio

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlmodel import Session, select

from .. import push
from ..db import get_session
from ..models import PushSubscription

router = APIRouter(prefix="/api/push")


class Keys(BaseModel):
    p256dh: str
    auth: str


class SubscriptionIn(BaseModel):
    endpoint: str
    keys: Keys


@router.get("/key")
def public_key():
    return {"key": push.load_or_create_vapid(push.KEY_DIR)[1]}


@router.post("/subscribe")
def subscribe(body: SubscriptionIn, session: Session = Depends(get_session)):
    sub = session.exec(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)).first()
    sub = sub or PushSubscription(endpoint=body.endpoint, p256dh="", auth="")
    sub.p256dh, sub.auth = body.keys.p256dh, body.keys.auth
    session.add(sub)
    session.commit()
    return {"ok": True}


@router.post("/test")
async def test_push():
    await asyncio.to_thread(push.send_ring_push, 0, "Test notification")
    return {"ok": True}
