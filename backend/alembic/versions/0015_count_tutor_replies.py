"""Make counting a student's tutor replies today fast

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-24

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # It starts with the account too, so it replaces the old index.
    op.create_index("ix_tutor_turns_by_day", "tutor_turns", ["account_id", "created_at"])
    op.drop_index("ix_tutor_turns_account_id", table_name="tutor_turns")


def downgrade() -> None:
    op.create_index("ix_tutor_turns_account_id", "tutor_turns", ["account_id"])
    op.drop_index("ix_tutor_turns_by_day", table_name="tutor_turns")
