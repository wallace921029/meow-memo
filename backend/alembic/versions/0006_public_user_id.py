"""Add an eight-digit public user ID while preserving existing UUIDs."""

import sqlalchemy as sa
from alembic import op

from app.core.public_ids import backfill_public_ids

revision = "0006_public_user_id"
down_revision = "0005_user_uuid"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    # The local SQLite startup upgrade may already have populated the column.
    columns = {c["name"]: c for c in sa.inspect(conn).get_columns("users")}
    if "public_id" not in columns:
        op.add_column("users", sa.Column("public_id", sa.String(8), nullable=True))
    backfill_public_ids(conn)
    if "public_id" not in columns or columns["public_id"]["nullable"]:
        with op.batch_alter_table("users") as batch:
            batch.alter_column("public_id", existing_type=sa.String(8), nullable=False)
    if "ix_users_public_id" not in {i["name"] for i in sa.inspect(conn).get_indexes("users")}:
        op.create_index("ix_users_public_id", "users", ["public_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_public_id", table_name="users")
    op.drop_column("users", "public_id")
