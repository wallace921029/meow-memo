"""Short, shareable account identifiers, distinct from the internal tenant ID."""

import secrets

from sqlalchemy import Connection, text


def new_public_id() -> str:
    return str(10_000_000 + secrets.randbelow(90_000_000))


def backfill_public_ids(conn: Connection) -> None:
    """Assign IDs once, including when a local SQLite upgrade is resumed."""
    pending = conn.execute(
        text("SELECT id FROM users WHERE public_id IS NULL OR public_id = ''")
    ).scalars()
    used = None
    for ids in pending.partitions(500):
        if used is None:
            used = set(conn.scalars(text("SELECT public_id FROM users WHERE public_id <> ''")))
        updates = []
        for user_id in ids:
            candidate = new_public_id()
            while candidate in used:
                candidate = new_public_id()
            used.add(candidate)
            updates.append({"id": user_id, "public_id": candidate})
        conn.execute(
            text("UPDATE users SET public_id = :public_id WHERE id = :id "
                 "AND (public_id IS NULL OR public_id = '')"),
            updates,
        )
