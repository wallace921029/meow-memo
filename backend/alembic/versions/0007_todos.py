"""add todo lists, todo items, and todo subtasks tables

Revision ID: 0007_todos
Revises: 0006_public_user_id
Create Date: 2026-12-29 19:15:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0007_todos"
down_revision = "0006_public_user_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "todo_lists",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("color", sa.String(length=24), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_todo_lists_tenant_deleted", "todo_lists", ["tenant_id", "deleted_at"])

    op.create_table(
        "todo_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "list_id",
            sa.String(length=36),
            sa.ForeignKey("todo_lists.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column(
            "linked_note_id",
            sa.String(length=36),
            sa.ForeignKey("notes.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_type", sa.String(length=16), nullable=False, server_default="human"),
        sa.Column("source_label", sa.String(length=120), nullable=True),
        sa.Column("source_key_id", sa.String(length=36), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_todo_items_tenant_deleted", "todo_items", ["tenant_id", "deleted_at"])
    op.create_index("ix_todo_items_tenant_list", "todo_items", ["tenant_id", "list_id", "deleted_at"])
    op.create_index(
        "ix_todo_items_tenant_status_due",
        "todo_items",
        ["tenant_id", "is_completed", "due_date", "deleted_at"],
    )

    op.create_table(
        "todo_subtasks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "todo_id",
            sa.String(length=36),
            sa.ForeignKey("todo_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("is_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_todo_subtasks_tenant_todo", "todo_subtasks", ["tenant_id", "todo_id"])


def downgrade() -> None:
    op.drop_index("ix_todo_subtasks_tenant_todo", table_name="todo_subtasks")
    op.drop_table("todo_subtasks")
    op.drop_index("ix_todo_items_tenant_status_due", table_name="todo_items")
    op.drop_index("ix_todo_items_tenant_list", table_name="todo_items")
    op.drop_index("ix_todo_items_tenant_deleted", table_name="todo_items")
    op.drop_table("todo_items")
    op.drop_index("ix_todo_lists_tenant_deleted", table_name="todo_lists")
    op.drop_table("todo_lists")
