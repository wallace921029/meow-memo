"""add file_assets table for built-in file storage

Revision ID: 0012_file_assets
Revises: 0011_user_levels
Create Date: 2026-12-30 12:45:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_file_assets"
down_revision = "0011_user_levels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    tables = set(sa.inspect(conn).get_table_names())
    if "file_assets" not in tables:
        op.create_table(
            "file_assets",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "uploaded_by_user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("resource_type", sa.String(length=16), nullable=True),
            sa.Column("resource_id", sa.String(length=36), nullable=True),
            sa.Column("original_filename", sa.String(length=255), nullable=False),
            sa.Column("mime_type", sa.String(length=128), nullable=False),
            sa.Column("extension", sa.String(length=24), nullable=False, server_default=""),
            sa.Column("category", sa.String(length=16), nullable=False, server_default="other"),
            sa.Column("size_bytes", sa.BigInteger(), nullable=False),
            sa.Column("sha256", sa.String(length=64), nullable=False),
            sa.Column(
                "storage_backend", sa.String(length=16), nullable=False, server_default="local"
            ),
            sa.Column("storage_key", sa.String(length=512), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_file_assets_tenant_created", "file_assets", ["tenant_id", "created_at"])
        op.create_index("ix_file_assets_resource", "file_assets", ["resource_type", "resource_id"])
        op.create_index("ix_file_assets_tenant_category", "file_assets", ["tenant_id", "category"])


def downgrade() -> None:
    op.drop_index("ix_file_assets_tenant_category", table_name="file_assets")
    op.drop_index("ix_file_assets_resource", table_name="file_assets")
    op.drop_index("ix_file_assets_tenant_created", table_name="file_assets")
    op.drop_table("file_assets")
