from __future__ import annotations

import uuid

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection


def move_platform_invite_code(conn: Connection) -> None:
    """Turn the former platform-wide code into a regular unlimited one, then drop its table.

    Shared by Alembic and the startup migration for existing local databases. Codes that were
    already handed out keep working. Dropping the old table makes this run only once.
    """
    if "platform_settings" not in inspect(conn).get_table_names():
        return
    owner = conn.execute(
        text("SELECT id FROM users WHERE is_superadmin ORDER BY created_at LIMIT 1")
    ).scalar()
    if owner is not None:
        conn.execute(
            text(
                "INSERT INTO invite_codes"
                " (id, tenant_id, code, note, used_count, created_at, updated_at)"
                " SELECT :id, :owner, UPPER(invite_code), :note, invite_code_usage_count,"
                " invite_code_updated_at, invite_code_updated_at"
                " FROM platform_settings WHERE id = 1"
            ),
            {"id": str(uuid.uuid4()), "owner": owner, "note": "原平台通用邀请码"},
        )
    conn.execute(text("DROP TABLE platform_settings"))
