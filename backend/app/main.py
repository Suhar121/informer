from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from . import db, scheduler
from .routes import calls as calls_routes
from .routes import chat as chat_routes
from .routes import ws as ws_routes
from .routes import push as push_routes
from .routes import settings as settings_routes
from .routes import tasks as tasks_routes
from .routes import tts as tts_routes

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB = f"sqlite:///{BACKEND_DIR / 'agentcall.db'}"
DEFAULT_DIST = BACKEND_DIR.parent / "frontend" / "dist"


def create_app(db_url: str = DEFAULT_DB, start_scheduler: bool = True, dist_dir: Optional[str] = None) -> FastAPI:
    db.init_db(db_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_scheduler:
            scheduler.init(start=True)
            scheduler.cleanup_stale_calls(db.utcnow())
            await scheduler.catch_up(db.utcnow())
            scheduler.reschedule_all()
        try:
            yield
        finally:
            if start_scheduler:
                scheduler.shutdown()

    app = FastAPI(title="Agent Call", lifespan=lifespan)
    app.include_router(settings_routes.router)
    app.include_router(tasks_routes.router)
    app.include_router(chat_routes.router)
    app.include_router(calls_routes.router)
    app.include_router(ws_routes.router)
    app.include_router(push_routes.router)
    app.include_router(tts_routes.router)
    _mount_frontend(app, Path(dist_dir) if dist_dir else DEFAULT_DIST)
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built React app, with SPA fallback so deep links survive reloads."""
    if not (dist / "index.html").exists():
        return
    dist = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/") or path == "api":
            raise HTTPException(404, "Not found")
        f = (dist / path).resolve()
        if path and f.is_file() and dist in f.parents:
            headers = {"Cache-Control": "no-cache"} if f.name in ("sw.js", "index.html") else None
            return FileResponse(f, headers=headers)
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
