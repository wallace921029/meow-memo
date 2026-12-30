from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection


def move_embeddings(conn: Connection) -> None:
    """Move the former one-vector-per-item table into `embedding_chunks`.

    Shared by Alembic and the startup migration for existing local databases. Short notes and
    memories are embedded as before, so their vectors stay valid. Longer notes may now consist
    of several chunks: an empty `source_hash` makes the next index run look at them again.
    """
    if "embeddings" not in inspect(conn).get_table_names():
        return
    conn.execute(
        text(
            "INSERT INTO embedding_chunks (id, tenant_id, target_type, target_id, chunk_index,"
            " start_offset, end_offset, model_signature, content_hash, source_hash, dimensions,"
            " vector_bytes, updated_at)"
            " SELECT id, tenant_id, target_type, target_id, 0, 0, 0, model_signature, content_hash,"
            " CASE WHEN target_type = 'note' AND EXISTS (SELECT 1 FROM notes WHERE notes.id = target_id"
            " AND LENGTH(notes.content) > 400) THEN '' ELSE content_hash END,"
            " dimensions, vector_bytes, updated_at FROM embeddings"
        )
    )
    conn.execute(text("DROP TABLE embeddings"))
