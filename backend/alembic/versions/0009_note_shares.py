"""add note_shares table for public read-only note sharing

Revision ID: 0009_note_shares
Revises: 0008_tasks
Create Date: 2026-12-30 10:16:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0009_note_shares"
down_revision = "0008_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "note_shares",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "note_id",
            sa.String(length=36),
            sa.ForeignKey("notes.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("share_token", sa.String(length=32), nullable=False, unique=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("show_author", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("view_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_note_shares_share_token", "note_shares", ["share_token"], unique=True)
    op.create_index("ix_note_shares_tenant_enabled", "note_shares", ["tenant_id", "is_enabled"])


def downgrade() -> None:
    op.drop_index("ix_note_shares_tenant_enabled", table_name="note_shares")
    op.drop_index("ix_note_shares_share_token", table_name="note_shares")
    op.drop_table("note_shares")
