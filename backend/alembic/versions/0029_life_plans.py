"""Plan presentation, note links and archive."""

from alembic import op
from app.core.plans import PLAN_COLUMNS, ensure_plan_columns

revision = "0029_life_plans"
down_revision = "0028_wiki_scopes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    ensure_plan_columns(op.get_bind())


def downgrade() -> None:
    for name in PLAN_COLUMNS:
        op.drop_column("task_projects", name)
