"""Add the switch that lets anyone register without an invite code."""

import sqlalchemy as sa
from alembic import op

revision = "0016_registration_settings"
down_revision = "0015_invite_codes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "registration_settings" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "registration_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("open_registration", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("registration_settings")
