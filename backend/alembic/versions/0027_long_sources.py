"""Long sources are compiled in parts that fit into the context of the model."""

import sqlalchemy as sa
from alembic import op

revision = "0027_long_sources"
down_revision = "0026_web_search"
branch_labels = None
depends_on = None

COLUMNS = (
    ("llm_models", "context_length", sa.Integer()),
    ("llm_models", "detected_context_length", sa.Integer()),
    ("wiki_compile_jobs", "progress", sa.JSON()),
)


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for table, name, kind in COLUMNS:
        if name not in {column["name"] for column in inspector.get_columns(table)}:
            op.add_column(table, sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    for table, name, _ in reversed(COLUMNS):
        op.drop_column(table, name)
