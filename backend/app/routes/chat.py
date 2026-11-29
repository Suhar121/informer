from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from ..agent import agent_reply
from ..db import get_session
from ..llm import LLMClient, LLMError
from ..models import Message

router = APIRouter(prefix="/api")


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def get_llm_client() -> Optional[LLMClient]:
    """None means: build the client from saved settings. Tests override this."""
    return None


def llm_error_response(e: LLMError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"error": str(e)})


@router.get("/chat")
def list_chat(session: Session = Depends(get_session)):
    rows = session.exec(
        select(Message).where(col(Message.call_id).is_(None))
        .order_by(col(Message.created_at).desc(), col(Message.id).desc()).limit(100)
    ).all()
    return list(reversed(rows))


@router.post("/chat")
async def send_chat(body: TextIn, session: Session = Depends(get_session),
                    client: Optional[LLMClient] = Depends(get_llm_client)):
    try:
        return {"reply": await agent_reply(session, body.text, None, client=client)}
    except LLMError as e:
        return llm_error_response(e)
