"""Add free Concepts and Premium

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Every Concept starts as Premium. Staff choose the free ones.
    op.add_column(
        "concepts", sa.Column("is_free", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.create_table(
        "premium_access",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "premium_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("change", sa.String(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("change IN ('granted', 'ended')", name="premium_changes_change"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_premium_changes_account_id", "premium_changes", ["account_id"])
    op.create_table(
        "free_concept_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("concept_code", sa.String(), nullable=False),
        sa.Column("free", sa.Boolean(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["concept_code"], ["concepts.code"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_free_concept_changes_concept_code", "free_concept_changes", ["concept_code"]
    )


def downgrade() -> None:
    # This loses who has Premium, which Concepts are free, and the record of both.
    op.drop_table("free_concept_changes")
    op.drop_table("premium_changes")
    op.drop_table("premium_access")
    op.drop_column("concepts", "is_free")
