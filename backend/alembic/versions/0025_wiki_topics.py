"""Settings and state of sorting the Wiki into topics every day."""

import sqlalchemy as sa
from alembic import op

revision = "0025_wiki_topics"
down_revision = "0024_wiki_compile_jobs"
branch_labels = None
depends_on = None

TABLE = "wiki_configs"


def upgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}
    if "auto_wiki_organize" not in existing:
        op.add_column(
            TABLE,
            sa.Column("auto_wiki_organize", sa.Boolean(), server_default=sa.false(), nullable=False),
        )
        # Accounts that let the model write their Wiki get it kept in order as well.
        op.execute("UPDATE wiki_configs SET auto_wiki_organize = auto_wiki_compile")
    for column in (
        sa.Column("topics_organized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("topics_next_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("topic_pins", sa.JSON(), nullable=True),
    ):
        if column.name not in existing:
            op.add_column(TABLE, column)


def downgrade() -> None:
    for name in ("topic_pins", "topics_next_at", "topics_organized_at", "auto_wiki_organize"):
        op.drop_column(TABLE, name)
