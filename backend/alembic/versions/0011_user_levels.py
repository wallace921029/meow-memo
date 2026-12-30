"""add user level column for 5-tier storage quotas

Revision ID: 0011_user_levels
Revises: 0010_friends_and_collaboration
Create Date: 2026-12-30 11:25:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0011_user_levels"
down_revision = "0010_friends_and_collaboration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    cols = {c["name"] for c in sa.inspect(conn).get_columns("users")}
    if "level" not in cols:
        op.add_column(
            "users",
            sa.Column("level", sa.Integer(), nullable=False, server_default="1"),
        )
        conn.execute(sa.text("UPDATE users SET level = 6 WHERE is_superadmin = true"))


def downgrade() -> None:
    op.drop_column("users", "level")
