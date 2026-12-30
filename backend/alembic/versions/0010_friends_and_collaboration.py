"""add friends, resource collaborators, and collaboration attribution columns

Revision ID: 0010_friends_and_collaboration
Revises: 0009_note_shares
Create Date: 2026-12-30 11:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0010_friends_and_collaboration"
down_revision = "0009_note_shares"
branch_labels = None
depends_on = None


def _has_table(conn: sa.Connection, name: str) -> bool:
    return name in set(sa.inspect(conn).get_table_names())


def _has_column(conn: sa.Connection, table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()

    if not _has_table(conn, "friend_requests"):
        op.create_table(
            "friend_requests",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "requester_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "recipient_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("message", sa.String(length=200), nullable=True),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            "ix_friend_requests_recipient_status",
            "friend_requests",
            ["recipient_id", "status"],
        )
        op.create_index(
            "ix_friend_requests_requester_status",
            "friend_requests",
            ["requester_id", "status"],
        )

    if not _has_table(conn, "friendships"):
        op.create_table(
            "friendships",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "friend_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("remark", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "friend_id", name="uq_friendships_user_friend"),
        )
        op.create_index("ix_friendships_user_id", "friendships", ["user_id"])
        op.create_index("ix_friendships_friend_id", "friendships", ["friend_id"])

    if not _has_table(conn, "resource_collaborators"):
        op.create_table(
            "resource_collaborators",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("resource_type", sa.String(length=24), nullable=False),
            sa.Column("resource_id", sa.String(length=36), nullable=False),
            sa.Column(
                "owner_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(length=16), nullable=False, server_default="editor"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "resource_type",
                "resource_id",
                "user_id",
                name="uq_resource_collaborators_target_user",
            ),
        )
        op.create_index(
            "ix_resource_collab_user_type",
            "resource_collaborators",
            ["user_id", "resource_type"],
        )
        op.create_index(
            "ix_resource_collab_resource",
            "resource_collaborators",
            ["resource_type", "resource_id"],
        )
        op.create_index(
            "ix_resource_collab_owner_user",
            "resource_collaborators",
            ["owner_id", "user_id"],
        )

    if not _has_column(conn, "notes", "version"):
        op.add_column(
            "notes",
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        )
    if not _has_column(conn, "notes", "created_by_user_id"):
        op.add_column("notes", sa.Column("created_by_user_id", sa.String(length=36), nullable=True))
    if not _has_column(conn, "notes", "updated_by_user_id"):
        op.add_column("notes", sa.Column("updated_by_user_id", sa.String(length=36), nullable=True))

    if not _has_column(conn, "todo_items", "assignee_user_id"):
        op.add_column("todo_items", sa.Column("assignee_user_id", sa.String(length=36), nullable=True))
    if not _has_column(conn, "todo_items", "created_by_user_id"):
        op.add_column(
            "todo_items", sa.Column("created_by_user_id", sa.String(length=36), nullable=True)
        )
    if not _has_column(conn, "todo_items", "updated_by_user_id"):
        op.add_column(
            "todo_items", sa.Column("updated_by_user_id", sa.String(length=36), nullable=True)
        )

    if not _has_column(conn, "task_items", "assignee_user_id"):
        op.add_column("task_items", sa.Column("assignee_user_id", sa.String(length=36), nullable=True))
    if not _has_column(conn, "task_items", "created_by_user_id"):
        op.add_column(
            "task_items", sa.Column("created_by_user_id", sa.String(length=36), nullable=True)
        )
    if not _has_column(conn, "task_items", "updated_by_user_id"):
        op.add_column(
            "task_items", sa.Column("updated_by_user_id", sa.String(length=36), nullable=True)
        )


def downgrade() -> None:
    op.drop_column("task_items", "updated_by_user_id")
    op.drop_column("task_items", "created_by_user_id")
    op.drop_column("task_items", "assignee_user_id")
    op.drop_column("todo_items", "updated_by_user_id")
    op.drop_column("todo_items", "created_by_user_id")
    op.drop_column("todo_items", "assignee_user_id")
    op.drop_column("notes", "updated_by_user_id")
    op.drop_column("notes", "created_by_user_id")
    op.drop_column("notes", "version")

    op.drop_index("ix_resource_collab_owner_user", table_name="resource_collaborators")
    op.drop_index("ix_resource_collab_resource", table_name="resource_collaborators")
    op.drop_index("ix_resource_collab_user_type", table_name="resource_collaborators")
    op.drop_table("resource_collaborators")

    op.drop_index("ix_friendships_friend_id", table_name="friendships")
    op.drop_index("ix_friendships_user_id", table_name="friendships")
    op.drop_table("friendships")

    op.drop_index("ix_friend_requests_requester_status", table_name="friend_requests")
    op.drop_index("ix_friend_requests_recipient_status", table_name="friend_requests")
    op.drop_table("friend_requests")
