from __future__ import annotations

import pytest
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from app.core.migrations import BACKEND_DIR, SchemaVersionError, require_current_schema


@pytest.fixture
def conn():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        yield connection
    engine.dispose()


def stamp(conn, revision: str) -> None:
    scripts = ScriptDirectory(str(BACKEND_DIR / "alembic"))
    MigrationContext.configure(conn).stamp(scripts, revision)


def test_current_schema_is_accepted(conn):
    stamp(conn, "head")
    require_current_schema(conn)


@pytest.mark.parametrize("revision", [None, "0024_wiki_compile_jobs"])
def test_empty_or_old_schema_asks_for_an_upgrade(conn, revision):
    if revision:
        stamp(conn, revision)
    with pytest.raises(SchemaVersionError, match="alembic upgrade head"):
        require_current_schema(conn)


def test_tables_without_a_version_are_not_upgraded(conn):
    conn.execute(text("CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)"))
    with pytest.raises(SchemaVersionError, match="alembic stamp head"):
        require_current_schema(conn)


def test_schema_of_a_newer_version_is_named(conn):
    stamp(conn, "head")
    conn.execute(text("UPDATE alembic_version SET version_num = '9999_future'"))
    with pytest.raises(SchemaVersionError, match="9999_future"):
        require_current_schema(conn)
