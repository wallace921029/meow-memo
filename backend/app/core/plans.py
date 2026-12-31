"""Additive migration shared by startup and Alembic. Existing stages stay intact."""

from sqlalchemy import Connection, DateTime, String, inspect, text

PLAN_COLUMNS = {
    "archived_at": DateTime(timezone=True),
    "icon": String(32),
    "cover": String(24),
    "linked_note_id": String(36),
}


def ensure_plan_columns(conn: Connection) -> None:
    inspector = inspect(conn)
    if not inspector.has_table("task_projects"):
        return
    existing = {c["name"] for c in inspector.get_columns("task_projects")}
    for name, kind in PLAN_COLUMNS.items():
        if name not in existing:
            sql_type = kind.compile(dialect=conn.dialect)
            conn.execute(text(f"ALTER TABLE task_projects ADD COLUMN {name} {sql_type}"))
