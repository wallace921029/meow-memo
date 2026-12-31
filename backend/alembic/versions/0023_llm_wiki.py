"""Add LLM Wiki tables: note_links, note_revisions, llm_models, wiki_configs."""

import sqlalchemy as sa
from alembic import op

revision = "0023_llm_wiki"
down_revision = "0022_knowledge_base_color"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())

    if "note_links" not in existing:
        op.create_table(
            "note_links",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_note_id", sa.String(length=36), sa.ForeignKey("notes.id", ondelete="CASCADE"), nullable=False),
            sa.Column("target_type", sa.String(length=16), nullable=False),
            sa.Column("target_note_id", sa.String(length=36), sa.ForeignKey("notes.id", ondelete="SET NULL"), nullable=True),
            sa.Column(
                "target_knowledge_doc_id",
                sa.String(length=36),
                sa.ForeignKey("knowledge_documents.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("target_ref", sa.String(length=255), nullable=False),
            sa.Column("display_text", sa.String(length=255), nullable=True),
            sa.Column("context_snippet", sa.String(length=300), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_note_links_tenant_source", "note_links", ["tenant_id", "source_note_id"])
        op.create_index("ix_note_links_tenant_target_note", "note_links", ["tenant_id", "target_note_id"])
        op.create_index("ix_note_links_tenant_target_kb", "note_links", ["tenant_id", "target_knowledge_doc_id"])
        op.create_index("ix_note_links_tenant_ref", "note_links", ["tenant_id", "target_type", "target_ref"])

    if "note_revisions" not in existing:
        op.create_table(
            "note_revisions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("note_id", sa.String(length=36), sa.ForeignKey("notes.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("content", sa.Text(), nullable=False, server_default=""),
            sa.Column("change_source", sa.String(length=16), nullable=False, server_default="human"),
            sa.Column("change_summary", sa.String(length=300), nullable=True),
            sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_note_revisions_note_created", "note_revisions", ["note_id", "created_at"])
        op.create_index("ix_note_revisions_tenant_note", "note_revisions", ["tenant_id", "note_id"])

    if "llm_models" not in existing:
        op.create_table(
            "llm_models",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(length=24), nullable=False),
            sa.Column("base_url", sa.String(length=512), nullable=False),
            sa.Column("api_key_encrypted", sa.Text(), nullable=True),
            sa.Column("model", sa.String(length=255), nullable=False),
            sa.Column("temperature", sa.Float(), nullable=True),
            sa.Column("top_p", sa.Float(), nullable=True),
            sa.Column("max_tokens", sa.Integer(), nullable=True),
            sa.Column("timeout_seconds", sa.Integer(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_llm_models_tenant_id", "llm_models", ["tenant_id"])
        op.create_index(
            "uq_llm_models_active",
            "llm_models",
            ["tenant_id"],
            unique=True,
            sqlite_where=sa.text("is_active"),
            postgresql_where=sa.text("is_active"),
        )

    if "wiki_configs" not in existing:
        op.create_table(
            "wiki_configs",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("wiki_group_id", sa.String(length=36), sa.ForeignKey("note_groups.id", ondelete="SET NULL"), nullable=True),
            sa.Column("custom_schema", sa.Text(), nullable=False, server_default=""),
            sa.Column("auto_embedding", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("auto_wiki_compile", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("tenant_id", name="uq_wiki_configs_tenant"),
        )


def downgrade() -> None:
    op.drop_table("wiki_configs")
    op.drop_table("llm_models")
    op.drop_table("note_revisions")
    op.drop_table("note_links")
