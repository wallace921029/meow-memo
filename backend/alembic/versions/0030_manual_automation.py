"""Automatic vectors are off until the user turns them on, and the Wiki can be built once."""

import sqlalchemy as sa
from alembic import op

revision = "0030_manual_automation"
down_revision = "0029_life_plans"
branch_labels = None
depends_on = None

TABLE = "wiki_configs"


def upgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}
    if "wiki_build_requested" not in existing:
        op.add_column(
            TABLE,
            sa.Column("wiki_build_requested", sa.Boolean(), server_default=sa.false(), nullable=False),
        )
    with op.batch_alter_table(TABLE) as batch:
        batch.alter_column("auto_embedding", existing_type=sa.Boolean(), server_default=sa.false())
    # Where vectors are in use already, the search must not get worse unnoticed. An account without
    # a row had them switched on as well.
    op.execute(
        "INSERT INTO wiki_configs (id, tenant_id, custom_schema, auto_embedding, auto_wiki_compile, "
        "auto_wiki_organize, created_at, updated_at) "
        "SELECT DISTINCT tenant_id, tenant_id, '', true, false, false, "
        "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP FROM embedding_models "
        "WHERE is_active AND deleted_at IS NULL "
        "AND tenant_id NOT IN (SELECT tenant_id FROM wiki_configs)"
    )
    op.execute(
        "UPDATE wiki_configs SET auto_embedding = false WHERE tenant_id NOT IN "
        "(SELECT tenant_id FROM embedding_models WHERE is_active AND deleted_at IS NULL)"
    )


def downgrade() -> None:
    with op.batch_alter_table(TABLE) as batch:
        batch.alter_column("auto_embedding", existing_type=sa.Boolean(), server_default=sa.true())
    op.drop_column(TABLE, "wiki_build_requested")
