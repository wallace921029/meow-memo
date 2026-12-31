"""API keys get scopes for the Wiki, apart from those for the other notes."""

import sqlalchemy as sa
from alembic import op

from app.core.mcp_scopes import COLUMN, TABLE, split_note_scopes

revision = "0028_wiki_scopes"
down_revision = "0027_long_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    split_note_scopes(op.get_bind())


def downgrade() -> None:
    conn = op.get_bind()
    keys = sa.table(TABLE, sa.column("id", sa.String), sa.column("scopes", sa.JSON))
    for key_id, scopes in conn.execute(sa.select(keys.c.id, keys.c.scopes)).all():
        # A key for the Wiki only must not turn into one for all notes.
        kept = [scope for scope in scopes or [] if not scope.startswith("wiki:")]
        conn.execute(sa.update(keys).where(keys.c.id == key_id).values(scopes=kept))
    op.drop_column(TABLE, COLUMN)
