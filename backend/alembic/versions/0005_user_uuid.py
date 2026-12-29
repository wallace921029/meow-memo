"""Give each user a shareable UUID independent of the tenant primary key."""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "0005_user_uuid"
down_revision = "0004_user_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    sqlite = conn.dialect.name == "sqlite"
    # Local SQLite databases can already have the column from app startup.
    columns = {c["name"] for c in sa.inspect(conn).get_columns("users")}
    if "uuid" not in columns:
        op.add_column("users", sa.Column("uuid", sa.String(36), nullable=True))

    pending = conn.execute(sa.text("SELECT id FROM users WHERE uuid IS NULL OR uuid = ''")).scalars()
    for ids in pending.partitions(500):
        conn.execute(
            sa.text("UPDATE users SET uuid = :uuid WHERE id = :id"),
            [{"id": user_id, "uuid": str(uuid4())} for user_id in ids],
        )

    if "uuid" not in columns:
        with op.batch_alter_table("users") as batch:
            batch.alter_column("uuid", existing_type=sa.String(36), nullable=False)
    if not sqlite or "ix_users_uuid" not in {i["name"] for i in sa.inspect(conn).get_indexes("users")}:
        op.create_index("ix_users_uuid", "users", ["uuid"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_uuid", table_name="users")
    op.drop_column("users", "uuid")
