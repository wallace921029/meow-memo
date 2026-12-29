from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timezone

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_engine(database_url: str | None = None) -> AsyncEngine:
    settings = get_settings()
    url = database_url or settings.normalized_database_url
    is_sqlite = url.startswith("sqlite")

    if is_sqlite:
        if database_url is None:
            settings.ensure_sqlite_dir()
        is_memory = ":memory:" in url
        kwargs: dict = {
            "connect_args": {"check_same_thread": False},
            "future": True,
        }
        if is_memory:
            kwargs["poolclass"] = StaticPool
        eng = create_async_engine(url, **kwargs)

        @event.listens_for(eng.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return eng

    return create_async_engine(
        url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        future=True,
    )


engine = build_engine()
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db(target_engine: AsyncEngine | None = None) -> None:
    import app.models.models  # noqa: F401
    from sqlalchemy import inspect, text

    eng = target_engine or engine
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # Lightweight schema evolution for pre-existing local SQLite dev DBs
        def _ensure_sqlite_compat_columns(sync_conn) -> None:
            inspector = inspect(sync_conn)
            tables = set(inspector.get_table_names())
            if "users" in tables:
                cols = {c["name"] for c in inspector.get_columns("users")}
                if "is_superadmin" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE users ADD COLUMN is_superadmin BOOLEAN NOT NULL DEFAULT 0")
                    )
            if "mcp_api_keys" in tables:
                cols = {c["name"] for c in inspector.get_columns("mcp_api_keys")}
                if "key_encrypted" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE mcp_api_keys ADD COLUMN key_encrypted TEXT")
                    )

        await conn.run_sync(_ensure_sqlite_compat_columns)
