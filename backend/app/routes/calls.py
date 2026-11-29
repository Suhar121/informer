from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlmodel import Session, col, select

from .. import calls
from .. import hub as hub_mod
from ..agent import agent_opening, agent_reply, stream_opening, stream_reply
from ..db import get_session, utcnow
from ..llm import LLMClient, LLMError
from ..models import Call, Message
from .chat import TextIn, get_llm_client, llm_error_response, ndjson

router = APIRouter(prefix="/api/calls")


def conflict(e: calls.CallConflict) -> JSONResponse:
    if e.status == "not_found":
        raise HTTPException(404, "Call not found")
    return JSONResponse(status_code=409, content={"error": "not_ringing" if e.status != "active" else "not_active", "status": e.status})


async def _with_opening(session: Session, call: Call, client: Optional[LLMClient]) -> dict:
    out = {"call": calls.call_out(session, call), "opening": None}
    try:
        out["opening"] = await agent_opening(session, call, client=client)
    except LLMError as e:
        out["error"] = str(e)
    return out


@router.get("")
def list_calls(session: Session = Depends(get_session)):
    rows = session.exec(select(Call).order_by(col(Call.created_at).desc(), col(Call.id).desc()).limit(200)).all()
    return [calls.call_out(session, c) for c in rows]


@router.get("/{call_id}")
def get_call(call_id: int, session: Session = Depends(get_session)):
    call = calls.get(session, call_id)
    if not call:
        raise HTTPException(404, "Call not found")
    msgs = session.exec(select(Message).where(Message.call_id == call_id).order_by(Message.created_at, Message.id)).all()
    return {**calls.call_out(session, call), "messages": msgs}


@router.post("")
async def start_call(defer_opening: bool = False, session: Session = Depends(get_session),
                     client: Optional[LLMClient] = Depends(get_llm_client)):
    call = calls.start_user_call(session, utcnow())
    if defer_opening:  # client will stream it from /opening/stream
        return {"call": calls.call_out(session, call), "opening": None}
    return await _with_opening(session, call, client)


@router.post("/{call_id}/accept")
async def accept_call(call_id: int, defer_opening: bool = False, session: Session = Depends(get_session),
                      client: Optional[LLMClient] = Depends(get_llm_client)):
    try:
        call = calls.accept(session, call_id, utcnow())
    except calls.CallConflict as e:
        return conflict(e)
    await hub_mod.hub.broadcast({"type": "taken", "call_id": call_id})
    if defer_opening:
        return {"call": calls.call_out(session, call), "opening": None}
    return await _with_opening(session, call, client)


def _require_active(session: Session, call_id: int) -> Optional[JSONResponse]:
    call = calls.get(session, call_id)
    if not call:
        raise HTTPException(404, "Call not found")
    if call.status != "active":
        return JSONResponse(status_code=409, content={"error": "not_active", "status": call.status})
    return None


@router.post("/{call_id}/opening/stream")
async def stream_call_opening(call_id: int, session: Session = Depends(get_session),
                              client: Optional[LLMClient] = Depends(get_llm_client)):
    return _require_active(session, call_id) or ndjson(stream_opening(call_id, client=client))


@router.post("/{call_id}/message/stream")
async def stream_call_message(call_id: int, body: TextIn, session: Session = Depends(get_session),
                              client: Optional[LLMClient] = Depends(get_llm_client)):
    return _require_active(session, call_id) or ndjson(stream_reply(body.text, call_id, client=client))


@router.post("/{call_id}/decline")
async def decline_call(call_id: int, session: Session = Depends(get_session)):
    try:
        call = calls.decline(session, call_id, utcnow())
    except calls.CallConflict as e:
        return conflict(e)
    await hub_mod.hub.broadcast({"type": "taken", "call_id": call_id})
    return calls.call_out(session, call)


@router.post("/{call_id}/message")
async def call_message(call_id: int, body: TextIn, session: Session = Depends(get_session),
                       client: Optional[LLMClient] = Depends(get_llm_client)):
    call = calls.get(session, call_id)
    if not call:
        raise HTTPException(404, "Call not found")
    if call.status != "active":
        return JSONResponse(status_code=409, content={"error": "not_active", "status": call.status})
    try:
        return {"reply": await agent_reply(session, body.text, call_id, client=client)}
    except LLMError as e:
        return llm_error_response(e)


@router.post("/{call_id}/hangup")
async def hang_up(call_id: int, session: Session = Depends(get_session)):
    try:
        call = calls.hang_up(session, call_id, utcnow())
    except calls.CallConflict as e:
        return conflict(e)
    await hub_mod.hub.broadcast({"type": "ended", "call_id": call_id})
    return calls.call_out(session, call)
