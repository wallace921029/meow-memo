"""Add knowledge bases with their documents and passages."""

import sqlalchemy as sa
from alembic import op

revision = "0019_knowledge"
down_revision = "0018_embedding_chunks"
branch_labels = None
depends_on = None


def _id() -> sa.Column:
    return sa.Column("id", sa.String(length=36), primary_key=True)


def _owner(name: str, target: str) -> sa.Column:
    return sa.Column(
        name, sa.String(length=36), sa.ForeignKey(f"{target}.id", ondelete="CASCADE"), nullable=False
    )


def _times() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    # The app may have created the tables already when it started.
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "knowledge_bases" not in tables:
        op.create_table(
            "knowledge_bases",
            _id(),
            _owner("tenant_id", "users"),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("description", sa.String(length=500), nullable=False),
            *_times(),
        )
        op.create_index("ix_knowledge_bases_tenant", "knowledge_bases", ["tenant_id", "deleted_at"])
    if "knowledge_documents" not in tables:
        op.create_table(
            "knowledge_documents",
            _id(),
            _owner("tenant_id", "users"),
            _owner("base_id", "knowledge_bases"),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("kind", sa.String(length=16), nullable=False),
            sa.Column("tags", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("error", sa.String(length=500), nullable=True),
            sa.Column("index_error", sa.String(length=500), nullable=True),
            sa.Column("char_count", sa.Integer(), nullable=False),
            sa.Column("page_count", sa.Integer(), nullable=True),
            sa.Column("passage_count", sa.Integer(), nullable=False),
            *_times(),
        )
        op.create_index(
            "ix_knowledge_documents_base", "knowledge_documents", ["base_id", "deleted_at"]
        )
        op.create_index(
            "ix_knowledge_documents_tenant", "knowledge_documents", ["tenant_id", "deleted_at"]
        )
        op.create_index("ix_knowledge_documents_status", "knowledge_documents", ["status"])
    if "knowledge_chunks" not in tables:
        op.create_table(
            "knowledge_chunks",
            _id(),
            _owner("tenant_id", "users"),
            _owner("document_id", "knowledge_documents"),
            sa.Column("chunk_index", sa.Integer(), nullable=False),
            sa.Column("start_offset", sa.Integer(), nullable=False),
            sa.Column("end_offset", sa.Integer(), nullable=False),
            sa.Column("page", sa.Integer(), nullable=True),
            sa.Column("headings", sa.Text(), nullable=False),
            sa.Column("lead", sa.Text(), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("model_signature", sa.String(length=512), nullable=True),
            sa.Column("dimensions", sa.Integer(), nullable=True),
            sa.Column("vector_bytes", sa.LargeBinary(), nullable=True),
            sa.UniqueConstraint("document_id", "chunk_index", name="uq_knowledge_chunk"),
        )
        op.create_index("ix_knowledge_chunks_tenant", "knowledge_chunks", ["tenant_id"])


def downgrade() -> None:
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_documents")
    op.drop_table("knowledge_bases")
