"""Keep the queue of automatic Wiki compilation in the database."""

import sqlalchemy as sa
from alembic import op

revision = "0024_wiki_compile_jobs"
down_revision = "0023_llm_wiki"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "wiki_compile_jobs" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "wiki_compile_jobs",
        sa.Column("kind", sa.String(length=16), primary_key=True),
        sa.Column("item_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_wiki_compile_jobs_waiting", "wiki_compile_jobs", ["tenant_id", "state", "run_after"]
    )


def downgrade() -> None:
    op.drop_table("wiki_compile_jobs")
