from __future__ import annotations

import re

from markdown_it import MarkdownIt
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

from app.services.frontmatter import parse_frontmatter

_MARKDOWN = MarkdownIt("commonmark").enable("table")
_IMAGE_PATH = re.compile(r"/api/v1/files/([\w-]+)/content(?:\?.*)?")


def inline_image_ids(content: str) -> set[str]:
    """Only rendered images count, excluding links, metadata and code examples."""
    if "/api/v1/files/" not in content:
        return set()
    _, body = parse_frontmatter(content)
    ids = set()
    for block in _MARKDOWN.parse(body):
        for token in block.children or ():
            if token.type == "image" and (
                match := _IMAGE_PATH.fullmatch(token.attrGet("src") or "")
            ):
                ids.add(match.group(1))
    return ids


def ensure_file_placement(conn: Connection) -> None:
    """Shared by Alembic and the startup migration for existing local databases."""
    if "placement" in {c["name"] for c in inspect(conn).get_columns("file_assets")}:
        return
    conn.execute(
        text(
            "ALTER TABLE file_assets ADD COLUMN placement VARCHAR(16) NOT NULL DEFAULT 'attachment'"
        )
    )
    notes = conn.execute(
        text("""
        SELECT n.id, n.content FROM notes n WHERE EXISTS (
            SELECT 1 FROM file_assets f
            WHERE f.resource_type = 'note' AND f.resource_id = n.id
              AND f.tenant_id = n.tenant_id AND f.category = 'image'
        )
    """)
    )
    update_image = text("""
        UPDATE file_assets SET placement = 'inline'
        WHERE id = :id AND resource_type = 'note' AND resource_id = :note_id AND category = 'image'
    """)
    for note_id, content in notes:
        ids = inline_image_ids(content)
        if ids:
            conn.execute(update_image, [{"id": file_id, "note_id": note_id} for file_id in ids])
