"""Remember where knowledge documents came from and where their pages begin."""

import sqlalchemy as sa
from alembic import op

revision = "0020_knowledge_web_pages"
down_revision = "0019_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The app may have added the column already when it started.
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("knowledge_documents")}
    if "source_url" not in columns:
        op.add_column(
            "knowledge_documents", sa.Column("source_url", sa.String(length=2048), nullable=True)
        )
    if "page_starts" not in columns:
        op.add_column("knowledge_documents", sa.Column("page_starts", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("knowledge_documents") as batch:
        batch.drop_column("page_starts")
        batch.drop_column("source_url")
