from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import hub as hub_mod

router = APIRouter()

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


def _origin_ok(origin: str | None) -> bool:
    """Browsers always send Origin on WebSockets; only this app's own pages may listen."""
    if not origin:
        return True  # non-browser client on this machine
    return urlparse(origin).hostname in LOCAL_HOSTS


@router.websocket("/ws")
async def events(ws: WebSocket):
    if not _origin_ok(ws.headers.get("origin")):
        await ws.close(code=1008)
        return
    h = hub_mod.hub
    await h.connect(ws)
    try:
        while True:
            await ws.receive_text()  # keepalive pings from the client; content ignored
    except WebSocketDisconnect:
        pass
    finally:
        h.disconnect(ws)
