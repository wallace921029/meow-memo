"""The service that searches the web for models whose provider does not."""

import sqlalchemy as sa
from alembic import op

revision = "0026_web_search"
down_revision = "0025_wiki_topics"
branch_labels = None
depends_on = None

TABLE = "web_search_configs"


def upgrade() -> None:
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_web_search_configs_tenant"),
    )


def downgrade() -> None:
    op.drop_table(TABLE)
