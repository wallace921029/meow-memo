"""add Jira-style task projects, status swimlane columns, task items, and task subtasks tables

Revision ID: 0008_tasks
Revises: 0007_todos
Create Date: 2026-12-30 09:35:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0008_tasks"
down_revision = "0007_todos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "task_projects",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("key", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("color", sa.String(length=24), nullable=True),
        sa.Column("next_issue_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_task_projects_tenant_deleted", "task_projects", ["tenant_id", "deleted_at"])
    op.create_index("ix_task_projects_tenant_key", "task_projects", ["tenant_id", "key"])

    op.create_table(
        "task_columns",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("task_projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=False, server_default="todo"),
        sa.Column("color", sa.String(length=24), nullable=True),
        sa.Column("wip_limit", sa.Integer(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_task_columns_tenant_project", "task_columns", ["tenant_id", "project_id"]
    )

    op.create_table(
        "task_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("task_projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "column_id",
            sa.String(length=36),
            sa.ForeignKey("task_columns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("issue_type", sa.String(length=16), nullable=False, server_default="task"),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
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
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_task_items_tenant_deleted", "task_items", ["tenant_id", "deleted_at"])
    op.create_index(
        "ix_task_items_tenant_project_col",
        "task_items",
        ["tenant_id", "project_id", "column_id", "deleted_at"],
    )

    op.create_table(
        "task_subtasks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            sa.String(length=36),
            sa.ForeignKey("task_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="todo"),
        sa.Column("is_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_task_subtasks_tenant_task", "task_subtasks", ["tenant_id", "task_id"])


def downgrade() -> None:
    op.drop_index("ix_task_subtasks_tenant_task", table_name="task_subtasks")
    op.drop_table("task_subtasks")
    op.drop_index("ix_task_items_tenant_project_col", table_name="task_items")
    op.drop_index("ix_task_items_tenant_deleted", table_name="task_items")
    op.drop_table("task_items")
    op.drop_index("ix_task_columns_tenant_project", table_name="task_columns")
    op.drop_table("task_columns")
    op.drop_index("ix_task_projects_tenant_key", table_name="task_projects")
    op.drop_index("ix_task_projects_tenant_deleted", table_name="task_projects")
    op.drop_table("task_projects")
