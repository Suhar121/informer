from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import hub as hub_mod

router = APIRouter()


@router.websocket("/ws")
async def events(ws: WebSocket):
    h = hub_mod.hub
    await h.connect(ws)
    try:
        while True:
            await ws.receive_text()  # keepalive pings from the client; content ignored
    except WebSocketDisconnect:
        pass
    finally:
        h.disconnect(ws)
