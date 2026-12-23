"""Add Hints, solutions and Fresh Problems to Attempts

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


FLAGS = ("assisted", "solution_opened")
COUNTS = ("hints_unlocked", "tries_since_hint")


def upgrade() -> None:
    for name in FLAGS:
        op.add_column(
            "attempts", sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    for name in COUNTS:
        op.add_column("attempts", sa.Column(name, sa.Integer(), server_default="0", nullable=False))
    # Work out which Attempts were a student's first at that Problem.
    op.add_column("attempts", sa.Column("fresh", sa.Boolean(), nullable=True))
    op.execute(
        "UPDATE attempts SET fresh = NOT EXISTS (SELECT 1 FROM attempts earlier"
        " WHERE earlier.account_id = attempts.account_id"
        " AND earlier.problem_code = attempts.problem_code"
        " AND earlier.started_at < attempts.started_at)"
    )
    op.alter_column("attempts", "fresh", nullable=False)


def downgrade() -> None:
    # This loses who had help.
    for name in ("fresh", *COUNTS, *FLAGS):
        op.drop_column("attempts", name)
