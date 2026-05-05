"""FastAPI app factory."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes_history import router as history_router
from .api.routes_plan import router as plan_router
from .api.routes_settings import router as settings_router
from .api.routes_sync import router as sync_router
from .api.routes_triggers import router as triggers_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .scheduler import start_scheduler, stop_scheduler

    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


def create_app() -> FastAPI:
    app = FastAPI(title="Ron — Personal Running Planner", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(plan_router)
    app.include_router(sync_router)
    app.include_router(triggers_router)
    app.include_router(settings_router)
    app.include_router(history_router)
    return app


app = create_app()
