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
from app.core.public_ids import backfill_public_ids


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
    from app.core.embedding_chunks import move_embeddings
    from app.core.embedding_models import move_embedding_configs
    from app.core.invite_codes import move_platform_invite_code
    from app.core.mcp_scopes import split_note_scopes
    from app.core.note_images import ensure_file_placement
    from app.core.plans import ensure_plan_columns
    from app.core.soft_delete import ensure_soft_delete_columns
    from app.models.models import new_uuid
    from sqlalchemy import inspect, text

    eng = target_engine or engine
    async with eng.begin() as conn:
        # Only SQLite is created and upgraded here. PostgreSQL belongs to Alembic.
        if conn.dialect.name != "sqlite":
            from app.core.migrations import require_current_schema

            await conn.run_sync(require_current_schema)
            return

        await conn.run_sync(Base.metadata.create_all)

        # Lightweight schema evolution for pre-existing local SQLite dev DBs
        def _ensure_sqlite_compat_columns(sync_conn) -> None:
            inspector = inspect(sync_conn)
            tables = set(inspector.get_table_names())
            if "file_assets" in tables:
                ensure_file_placement(sync_conn)
            ensure_soft_delete_columns(sync_conn)
            ensure_plan_columns(sync_conn)
            move_platform_invite_code(sync_conn)
            split_note_scopes(sync_conn)
            move_embedding_configs(sync_conn)
            move_embeddings(sync_conn)
            if "users" in tables:
                cols = {c["name"] for c in inspector.get_columns("users")}
                if "is_superadmin" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE users ADD COLUMN is_superadmin BOOLEAN NOT NULL DEFAULT 0")
                    )
                if "level" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE users ADD COLUMN level INTEGER NOT NULL DEFAULT 1")
                    )
                    sync_conn.execute(
                        text("UPDATE users SET level = 6 WHERE is_superadmin = 1")
                    )
                if "nickname" not in cols:
                    sync_conn.execute(text("ALTER TABLE users ADD COLUMN nickname VARCHAR(32)"))
                if "avatar" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE users ADD COLUMN avatar VARCHAR(16) NOT NULL DEFAULT 'lilac'")
                    )
                # Avoid rebuilding users here: SQLite foreign key cascades are enabled.
                if "uuid" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE users ADD COLUMN uuid VARCHAR(36) NOT NULL DEFAULT ''")
                    )
                missing = sync_conn.execute(text("SELECT id FROM users WHERE uuid = ''")).scalars()
                for ids in missing.partitions(500):
                    sync_conn.execute(
                        text("UPDATE users SET uuid = :uuid WHERE id = :id AND uuid = ''"),
                        [{"id": user_id, "uuid": new_uuid()} for user_id in ids],
                    )
                sync_conn.execute(
                    text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_uuid ON users (uuid)")
                )
                if "public_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE users ADD COLUMN public_id VARCHAR(8) NOT NULL DEFAULT ''")
                    )
                backfill_public_ids(sync_conn)
                sync_conn.execute(
                    text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_public_id ON users (public_id)")
                )
            if "mcp_api_keys" in tables:
                cols = {c["name"] for c in inspector.get_columns("mcp_api_keys")}
                if "key_encrypted" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE mcp_api_keys ADD COLUMN key_encrypted TEXT")
                    )
            if "notes" in tables:
                cols = {c["name"] for c in inspector.get_columns("notes")}
                if "version" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE notes ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
                    )
                if "created_by_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE notes ADD COLUMN created_by_user_id VARCHAR(36)")
                    )
                if "updated_by_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE notes ADD COLUMN updated_by_user_id VARCHAR(36)")
                    )
            if "knowledge_bases" in tables:
                cols = {c["name"] for c in inspector.get_columns("knowledge_bases")}
                if "color" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE knowledge_bases ADD COLUMN color VARCHAR(24)")
                    )
            if "knowledge_documents" in tables:
                cols = {c["name"] for c in inspector.get_columns("knowledge_documents")}
                if "source_url" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE knowledge_documents ADD COLUMN source_url VARCHAR(2048)")
                    )
                if "page_starts" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE knowledge_documents ADD COLUMN page_starts JSON")
                    )
                if "content" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE knowledge_documents ADD COLUMN content TEXT")
                    )
            if "todo_items" in tables:
                cols = {c["name"] for c in inspector.get_columns("todo_items")}
                if "assignee_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE todo_items ADD COLUMN assignee_user_id VARCHAR(36)")
                    )
                if "created_by_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE todo_items ADD COLUMN created_by_user_id VARCHAR(36)")
                    )
                if "updated_by_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE todo_items ADD COLUMN updated_by_user_id VARCHAR(36)")
                    )
            if "task_items" in tables:
                cols = {c["name"] for c in inspector.get_columns("task_items")}
                if "assignee_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE task_items ADD COLUMN assignee_user_id VARCHAR(36)")
                    )
                if "created_by_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE task_items ADD COLUMN created_by_user_id VARCHAR(36)")
                    )
                if "updated_by_user_id" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE task_items ADD COLUMN updated_by_user_id VARCHAR(36)")
                    )
            if "llm_models" in tables:
                cols = {c["name"] for c in inspector.get_columns("llm_models")}
                if "temperature" not in cols:
                    sync_conn.execute(text("ALTER TABLE llm_models ADD COLUMN temperature FLOAT"))
                if "top_p" not in cols:
                    sync_conn.execute(text("ALTER TABLE llm_models ADD COLUMN top_p FLOAT"))
                if "max_tokens" not in cols:
                    sync_conn.execute(text("ALTER TABLE llm_models ADD COLUMN max_tokens INTEGER"))
                if "timeout_seconds" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE llm_models ADD COLUMN timeout_seconds INTEGER")
                    )
                for name in ("context_length", "detected_context_length"):
                    if name not in cols:
                        sync_conn.execute(text(f"ALTER TABLE llm_models ADD COLUMN {name} INTEGER"))
            if "wiki_compile_jobs" in tables:
                cols = {c["name"] for c in inspector.get_columns("wiki_compile_jobs")}
                if "progress" not in cols:
                    sync_conn.execute(text("ALTER TABLE wiki_compile_jobs ADD COLUMN progress JSON"))
            if "wiki_configs" in tables:
                cols = {c["name"] for c in inspector.get_columns("wiki_configs")}
                if "auto_embedding" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE wiki_configs ADD COLUMN auto_embedding BOOLEAN NOT NULL DEFAULT 0")
                    )
                if "auto_wiki_compile" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE wiki_configs ADD COLUMN auto_wiki_compile BOOLEAN NOT NULL DEFAULT 0")
                    )
                if "wiki_build_requested" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE wiki_configs ADD COLUMN wiki_build_requested BOOLEAN NOT NULL DEFAULT 0")
                    )
                if "auto_wiki_organize" not in cols:
                    sync_conn.execute(
                        text("ALTER TABLE wiki_configs ADD COLUMN auto_wiki_organize BOOLEAN NOT NULL DEFAULT 0")
                    )
                    sync_conn.execute(
                        text("UPDATE wiki_configs SET auto_wiki_organize = auto_wiki_compile")
                    )
                for name, kind in (
                    ("topics_organized_at", "DATETIME"),
                    ("topics_next_at", "DATETIME"),
                    ("topic_pins", "JSON"),
                ):
                    if name not in cols:
                        sync_conn.execute(text(f"ALTER TABLE wiki_configs ADD COLUMN {name} {kind}"))

        await conn.run_sync(_ensure_sqlite_compat_columns)
