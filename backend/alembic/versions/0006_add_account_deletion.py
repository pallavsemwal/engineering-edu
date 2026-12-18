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
    # Consent withdrawn before this release was promised deletion too.
    op.execute("""
        UPDATE accounts SET deletion_requested_at = withdrawn.at
        FROM (
            SELECT student_id, min(created_at) AS at FROM consent_events
            WHERE action = 'withdrawn' GROUP BY student_id
        ) AS withdrawn
        WHERE accounts.id = withdrawn.student_id
    """)


def downgrade() -> None:
    op.drop_index("ix_accounts_deletion_requested_at", table_name="accounts")
    op.drop_column("accounts", "deletion_requested_at")
