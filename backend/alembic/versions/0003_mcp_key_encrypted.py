"""store encrypted mcp api key for repeated viewing

Revision ID: 0003_mcp_key_encrypted
Revises: 0002_superadmin_invite
Create Date: 2026-12-29 16:30:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_mcp_key_encrypted"
down_revision = "0002_superadmin_invite"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mcp_api_keys") as batch_op:
        batch_op.add_column(sa.Column("key_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("mcp_api_keys") as batch_op:
        batch_op.drop_column("key_encrypted")
