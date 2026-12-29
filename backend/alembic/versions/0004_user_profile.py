"""Store an optional display name and a preset cat avatar."""

from alembic import op
import sqlalchemy as sa

revision = "0004_user_profile"
down_revision = "0003_mcp_key_encrypted"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Local SQLite databases may already have been upgraded by init_db.
    existing = set()
    if not op.get_context().as_sql and op.get_bind().dialect.name == "sqlite":
        existing = {col["name"] for col in sa.inspect(op.get_bind()).get_columns("users")}
    if "nickname" not in existing:
        op.add_column("users", sa.Column("nickname", sa.String(32), nullable=True))
    if "avatar" not in existing:
        op.add_column("users", sa.Column("avatar", sa.String(16), nullable=False, server_default="lilac"))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("avatar")
        batch_op.drop_column("nickname")
