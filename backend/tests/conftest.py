from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import database
from app.main import create_app
from app.mcp.server import mcp_server
from app.services import llm as llm_service


@pytest.fixture
def file_database(monkeypatch, tmp_path):
    """For sessions that work at the same time. In memory, they would all share one connection.

    Has to be requested before `client`.
    """
    build_engine = database.build_engine
    url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setattr(database, "build_engine", lambda *args: build_engine(url))


@pytest.fixture(autouse=True)
def no_context_lookup(monkeypatch):
    """The size of a model is not asked for on the internet."""

    async def unknown(db, row):
        return None

    monkeypatch.setattr(llm_service, "_ask_context_length", unknown)


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[httpx.AsyncClient, None]:
    test_engine = database.build_engine("sqlite+aiosqlite:///:memory:")
    test_session_maker = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    orig_engine = database.engine
    orig_session_local = database.AsyncSessionLocal
    database.engine = test_engine
    database.AsyncSessionLocal = test_session_maker

    await database.init_db(test_engine)

    app = create_app()
    started = asyncio.Event()
    stop = asyncio.Event()

    async def _run_mcp_lifespan() -> None:
        async with mcp_server.session_manager.run():
            started.set()
            await stop.wait()

    lifespan_task = asyncio.create_task(_run_mcp_lifespan())
    await started.wait()

    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield ac
    finally:
        stop.set()
        await lifespan_task
        await test_engine.dispose()
        database.engine = orig_engine
        database.AsyncSessionLocal = orig_session_local


async def register_and_headers(
    client: httpx.AsyncClient,
    username: str,
    email: str,
    password: str = "secret123",
    invite_code: str | None = None,
) -> tuple[dict[str, str], dict]:
    _ = username  # kept for call-site clarity; registration only requires email + password
    payload: dict[str, str] = {"email": email, "password": password}
    if invite_code is not None:
        payload["invite_code"] = invite_code
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body


async def turn_on_vectors(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    """They are off by default, also with a model in use."""
    resp = await client.put("/api/v1/wiki/config", json={"auto_embedding": True}, headers=headers)
    assert resp.status_code == 200, resp.text


async def new_invite_code(client: httpx.AsyncClient, headers: dict[str, str], **limits) -> str:
    resp = await client.post("/api/v1/admin/invite-codes", json=limits, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()[0]["code"]
