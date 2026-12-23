"""Add conversations with the tutor

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tutor_conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["attempt_id"], ["attempts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("attempt_id"),
    )
    op.create_index("ix_tutor_conversations_account_id", "tutor_conversations", ["account_id"])
    op.create_table(
        "tutor_turns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("reply", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('writing', 'done', 'failed')", name="tutor_turns_status"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["tutor_conversations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "request_id"),
    )
    op.create_index("ix_tutor_turns_account_id", "tutor_turns", ["account_id"])
    op.create_index("ix_tutor_turns_created_at", "tutor_turns", ["created_at"])
    op.create_index("ix_tutor_turns_newest", "tutor_turns", ["conversation_id", "created_at", "id"])
    # One reply at a time, even if two messages arrive at once.
    op.create_index(
        "ix_tutor_turns_one_writing",
        "tutor_turns",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text("status = 'writing'"),
    )


def downgrade() -> None:
    # This deletes every conversation.
    op.drop_table("tutor_turns")
    op.drop_table("tutor_conversations")
