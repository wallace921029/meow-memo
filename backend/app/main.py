from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import init_db
from app.mcp.server import build_mcp_asgi_app, mcp_server
from app.services.embedding_queue import run_embedding_queue
from app.services.knowledge_worker import run_workers
from app.services.wiki_worker import run_automation_workers

settings = get_settings()


def create_app() -> FastAPI:
    mcp_asgi_app = build_mcp_asgi_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await init_db()
        async with (
            mcp_server.session_manager.run(),
            run_workers(),
            run_embedding_queue(),
            run_automation_workers(),
        ):
            yield

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "database": "sqlite" if settings.is_sqlite else "postgresql",
        }

    app.include_router(api_router)
    app.router.routes.append(
        Route("/mcp", endpoint=mcp_asgi_app, methods=["GET", "POST", "DELETE", "OPTIONS"])
    )
    return app


app = create_app()
