"""add superadmin flag and platform invite code settings

Revision ID: 0002_superadmin_invite
Revises: 0001_initial
Create Date: 2026-12-29 13:35:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_superadmin_invite"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("is_superadmin", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    op.create_table(
        "platform_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invite_code", sa.String(length=64), nullable=False),
        sa.Column("invite_code_usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invite_code_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "invite_code_updated_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_table("platform_settings")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("is_superadmin")
