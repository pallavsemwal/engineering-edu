"""Add account deletion

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts", sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Few accounts are ever waiting, so the index holds only those.
    op.create_index(
        "ix_accounts_deletion_requested_at",
        "accounts",
        ["deletion_requested_at"],
        postgresql_where=sa.text("deletion_requested_at IS NOT NULL"),
    )
    # Consent withdrawn before this release was promised deletion too. Only a student's newest
    # event counts, so anyone who consented again is left alone.
    op.execute("""
        UPDATE accounts SET deletion_requested_at = latest.created_at
        FROM (
            SELECT DISTINCT ON (student_id) student_id, action, created_at
            FROM consent_events
            ORDER BY student_id, created_at DESC
        ) AS latest
        WHERE accounts.id = latest.student_id AND latest.action = 'withdrawn'
    """)


def downgrade() -> None:
    # Dropping the column discards pending deletion requests: those accounts would never be deleted.
    op.drop_index("ix_accounts_deletion_requested_at", table_name="accounts")
    op.drop_column("accounts", "deletion_requested_at")
