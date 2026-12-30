"""Replace the single platform invite code with a table of limited codes."""

import sqlalchemy as sa
from alembic import op

from app.core.invite_codes import move_platform_invite_code

revision = "0015_invite_codes"
down_revision = "0014_soft_delete_children"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    if "invite_codes" not in sa.inspect(conn).get_table_names():
        op.create_table(
            "invite_codes",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("code", sa.String(length=64), nullable=False),
            sa.Column("note", sa.String(length=120), nullable=True),
            sa.Column("max_uses", sa.Integer(), nullable=True),
            sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_invite_codes_code", "invite_codes", ["code"], unique=True)
    move_platform_invite_code(conn)


def downgrade() -> None:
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
    # The old schema holds one code without limits. Without such a code the app generates a new one.
    op.execute(
        "INSERT INTO platform_settings"
        " (id, invite_code, invite_code_usage_count, invite_code_updated_at, invite_code_updated_by)"
        " SELECT 1, code, used_count, updated_at, tenant_id FROM invite_codes"
        " WHERE deleted_at IS NULL AND max_uses IS NULL AND expires_at IS NULL"
        " ORDER BY created_at DESC LIMIT 1"
    )
    op.drop_index("ix_invite_codes_code", table_name="invite_codes")
    op.drop_table("invite_codes")
