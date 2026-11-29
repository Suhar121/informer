"""Fan-out of call events to every open browser tab over WebSocket."""

import json
import logging

from fastapi import WebSocket

log = logging.getLogger(__name__)


class Hub:
    def __init__(self) -> None:
        self.sockets: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.sockets.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.sockets.discard(ws)

    async def broadcast(self, event: dict) -> None:
        text = json.dumps(event, default=str)
        for ws in list(self.sockets):
            try:
                await ws.send_text(text)
            except Exception:
                log.info("dropping dead websocket")
                self.disconnect(ws)


hub = Hub()
