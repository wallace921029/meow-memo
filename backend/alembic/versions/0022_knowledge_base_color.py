"""Add optional dot color to knowledge bases."""

import sqlalchemy as sa
from alembic import op

revision = "0022_knowledge_base_color"
down_revision = "0021_knowledge_text_content"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("knowledge_bases")}
    if "color" not in columns:
        op.add_column("knowledge_bases", sa.Column("color", sa.String(length=24), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("knowledge_bases") as batch:
        batch.drop_column("color")
