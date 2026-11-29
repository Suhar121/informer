from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from . import db, scheduler
from .routes import calls as calls_routes
from .routes import chat as chat_routes
from .routes import ws as ws_routes
from .routes import push as push_routes
from .routes import settings as settings_routes
from .routes import tasks as tasks_routes

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB = f"sqlite:///{BACKEND_DIR / 'agentcall.db'}"


def create_app(db_url: str = DEFAULT_DB, start_scheduler: bool = True) -> FastAPI:
    db.init_db(db_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_scheduler:
            scheduler.init(start=True)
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
    return app
