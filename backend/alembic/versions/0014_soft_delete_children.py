"""Send deleted files, subtasks and task columns to the trash."""

from alembic import op

from app.core.soft_delete import SOFT_DELETE_TABLES, ensure_soft_delete_columns

revision = "0014_soft_delete_children"
down_revision = "0013_note_images"
branch_labels = None
depends_on = None


def upgrade() -> None:
    ensure_soft_delete_columns(op.get_bind())


def downgrade() -> None:
    # Rows still in the trash would reappear once the marker is gone.
    for table in SOFT_DELETE_TABLES:
        op.execute(f"DELETE FROM {table} WHERE deleted_at IS NOT NULL")
        op.drop_column(table, "deleted_at")
