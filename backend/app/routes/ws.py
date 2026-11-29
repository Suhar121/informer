from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import hub as hub_mod

router = APIRouter()

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


def _origin_ok(origin: str | None, host: str | None) -> bool:
    """Browsers always send Origin on WebSockets; only this app's own pages may listen.
    Allowed: localhost pages (incl. the Vite dev server), or a page served by this same host (LAN access)."""
    if not origin:
        return True  # non-browser client
    parsed = urlparse(origin)
    if parsed.hostname in LOCAL_HOSTS:
        return True
    return bool(host) and parsed.netloc.lower() == host.lower()


@router.websocket("/ws")
async def events(ws: WebSocket):
    if not _origin_ok(ws.headers.get("origin"), ws.headers.get("host")):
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
