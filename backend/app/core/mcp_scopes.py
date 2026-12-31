"""The Wiki got scopes of its own. Keys from before keep the access they had."""

from __future__ import annotations

import json

from sqlalchemy import Connection, inspect, text

TABLE = "mcp_api_keys"
# There to do this only once: a later key without the scopes for the Wiki was made that way.
COLUMN = "scope_version"


def split_note_scopes(conn: Connection) -> None:
    inspector = inspect(conn)
    if TABLE not in inspector.get_table_names() or COLUMN in {
        column["name"] for column in inspector.get_columns(TABLE)
    }:
        return
    conn.execute(text(f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} INTEGER NOT NULL DEFAULT 2"))
    for key_id, raw in conn.execute(text(f"SELECT id, scopes FROM {TABLE}")).all():
        scopes = json.loads(raw) if isinstance(raw, str) else list(raw or [])
        added = [
            f"wiki:{access}"
            for access in ("read", "write")
            if f"notes:{access}" in scopes and f"wiki:{access}" not in scopes
        ]
        if added:
            conn.execute(
                text(f"UPDATE {TABLE} SET scopes = :scopes WHERE id = :id"),
                {"scopes": json.dumps([*scopes, *added]), "id": key_id},
            )
