from __future__ import annotations

from sqlalchemy import DateTime, inspect, text
from sqlalchemy.engine import Connection

# Tables that gained trash support after their creation.
SOFT_DELETE_TABLES = ("file_assets", "todo_subtasks", "task_subtasks", "task_columns")


def ensure_soft_delete_columns(conn: Connection) -> None:
    """Shared by Alembic and the startup migration for existing local databases."""
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    column_type = DateTime(timezone=True).compile(dialect=conn.dialect)
    for table in SOFT_DELETE_TABLES:
        if table not in tables:
            continue
        if "deleted_at" not in {c["name"] for c in inspector.get_columns(table)}:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN deleted_at {column_type}"))
