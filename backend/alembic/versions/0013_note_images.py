"""Separate inline note images from attachments."""

from alembic import op

from app.core.note_images import ensure_file_placement

revision = "0013_note_images"
down_revision = "0012_file_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    ensure_file_placement(op.get_bind())


def downgrade() -> None:
    op.drop_column("file_assets", "placement")
