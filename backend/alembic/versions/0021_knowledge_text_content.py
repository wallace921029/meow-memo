"""Store editable source text for text-based knowledge documents."""

import sqlalchemy as sa
from alembic import op

revision = "0021_knowledge_text_content"
down_revision = "0020_knowledge_web_pages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("knowledge_documents")}
    if "content" not in columns:
        op.add_column("knowledge_documents", sa.Column("content", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("knowledge_documents") as batch:
        batch.drop_column("content")
