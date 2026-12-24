"""Add what the tutor chose, and mistakes for the content team

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Empty for turns from before the tutor could choose.
    op.add_column("tutor_turns", sa.Column("action", sa.String(), nullable=True))
    op.add_column("tutor_turns", sa.Column("mistake", sa.String(), nullable=True))
    op.add_column("tutor_turns", sa.Column("hint", sa.Integer(), nullable=True))
    op.add_column("tutor_turns", sa.Column("fresh_problem", postgresql.JSONB(), nullable=True))
    op.create_table(
        "unlisted_mistakes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("problem_version_id", sa.Uuid(), nullable=False),
        sa.Column("concept_code", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("noticed_on", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["concept_code"], ["concepts.code"]),
        sa.ForeignKeyConstraint(["problem_version_id"], ["problem_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_unlisted_mistakes_concept_code", "unlisted_mistakes", ["concept_code"])


def downgrade() -> None:
    # This deletes the mistakes kept for the content team.
    op.drop_table("unlisted_mistakes")
    for name in ("fresh_problem", "hint", "mistake", "action"):
        op.drop_column("tutor_turns", name)
