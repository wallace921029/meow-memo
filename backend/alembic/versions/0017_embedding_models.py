"""Let an account keep several embedding models, one of them in use."""

import sqlalchemy as sa
from alembic import op

from app.core.embedding_models import move_embedding_configs

revision = "0017_embedding_models"
down_revision = "0016_registration_settings"
branch_labels = None
depends_on = None


def _tenant(**kwargs) -> sa.Column:
    return sa.Column(
        "tenant_id",
        sa.String(length=36),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        **kwargs,
    )


def upgrade() -> None:
    conn = op.get_bind()
    if "embedding_models" not in sa.inspect(conn).get_table_names():
        op.create_table(
            "embedding_models",
            sa.Column("id", sa.String(length=36), primary_key=True),
            _tenant(),
            sa.Column("provider", sa.String(length=16), nullable=False),
            sa.Column("base_url", sa.String(length=512), nullable=False),
            sa.Column("api_key_encrypted", sa.Text(), nullable=True),
            sa.Column("model", sa.String(length=255), nullable=False),
            sa.Column("dimensions", sa.Integer(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_indexed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_embedding_models_tenant_id", "embedding_models", ["tenant_id"])
        op.create_index(
            "uq_embedding_models_active",
            "embedding_models",
            ["tenant_id"],
            unique=True,
            sqlite_where=sa.text("is_active"),
            postgresql_where=sa.text("is_active"),
        )
    move_embedding_configs(conn)


def downgrade() -> None:
    op.create_table(
        "tenant_embedding_configs",
        _tenant(primary_key=True),
        sa.Column("base_url", sa.String(length=512), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=255), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("last_indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    # The old schema holds one config per account: keep the one in use.
    op.execute(
        "INSERT INTO tenant_embedding_configs (tenant_id, base_url, api_key_encrypted, model,"
        " dimensions, is_enabled, last_indexed_at, updated_at)"
        " SELECT tenant_id, base_url, api_key_encrypted, model, dimensions, is_active,"
        " last_indexed_at, updated_at FROM embedding_models WHERE is_active"
    )
    op.drop_table("embedding_models")
