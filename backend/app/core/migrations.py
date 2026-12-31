from __future__ import annotations

from pathlib import Path

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, inspect

BACKEND_DIR = Path(__file__).resolve().parents[2]


class SchemaVersionError(RuntimeError):
    """The database is not at the schema version that this code needs."""


def require_current_schema(conn: Connection) -> None:
    """Stop at startup, with the command to run, unless Alembic has brought the schema up to date."""
    scripts = ScriptDirectory(str(BACKEND_DIR / "alembic"))
    current = set(MigrationContext.configure(conn).get_current_heads())
    if current == set(scripts.get_heads()):
        return
    if not current and "users" in inspect(conn).get_table_names():
        raise SchemaVersionError(
            "The database has tables but no migration version. If this version of Meow Memo created "
            "them, run `uv run alembic stamp head` in backend/. Otherwise use an empty database."
        )
    if not current <= {script.revision for script in scripts.walk_revisions()}:
        raise SchemaVersionError(
            f"The database is at {', '.join(sorted(current))}, which this version of Meow Memo does "
            "not know. Update the code to the version that last migrated the database."
        )
    raise SchemaVersionError(
        "The database schema is not up to date. Run `uv run alembic upgrade head` in backend/."
    )
