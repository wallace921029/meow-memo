"""Store several vectors per note, one for each chunk of its text."""

import sqlalchemy as sa
from alembic import op

from app.core.embedding_chunks import move_embeddings

revision = "0018_embedding_chunks"
down_revision = "0017_embedding_models"
branch_labels = None
depends_on = None


def _common() -> list[sa.Column]:
    return [
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("target_id", sa.String(length=36), nullable=False),
        sa.Column("model_signature", sa.String(length=512), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("vector_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    conn = op.get_bind()
    if "embedding_chunks" not in sa.inspect(conn).get_table_names():
        op.create_table(
            "embedding_chunks",
            *_common(),
            sa.Column("chunk_index", sa.Integer(), nullable=False),
            sa.Column("start_offset", sa.Integer(), nullable=False),
            sa.Column("end_offset", sa.Integer(), nullable=False),
            sa.Column("source_hash", sa.String(length=64), nullable=False),
            sa.UniqueConstraint(
                "tenant_id", "target_type", "target_id", "chunk_index", name="uq_embedding_chunk"
            ),
        )
    move_embeddings(conn)


def downgrade() -> None:
    op.create_table(
        "embeddings",
        *_common(),
        sa.UniqueConstraint("tenant_id", "target_type", "target_id", name="uq_embedding_target"),
    )
    op.create_index("ix_embeddings_tenant_type", "embeddings", ["tenant_id", "target_type"])
    # The old schema holds one vector per item, so only items with a single chunk fit.
    op.execute(
        "INSERT INTO embeddings (id, tenant_id, target_type, target_id, model_signature,"
        " content_hash, dimensions, vector_bytes, updated_at)"
        " SELECT id, tenant_id, target_type, target_id, model_signature, content_hash,"
        " dimensions, vector_bytes, updated_at FROM embedding_chunks c WHERE NOT EXISTS"
        " (SELECT 1 FROM embedding_chunks o WHERE o.tenant_id = c.tenant_id"
        " AND o.target_type = c.target_type AND o.target_id = c.target_id AND o.id <> c.id)"
    )
    op.drop_table("embedding_chunks")
