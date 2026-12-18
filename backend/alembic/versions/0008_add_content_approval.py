"""Add content approval and the live Content Set

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VERSIONS = ("concept_versions", "problem_versions")


def upgrade() -> None:
    # Which Content Set students see. Empty means the Concept isn't visible yet.
    op.add_column("concepts", sa.Column("live_set_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "concepts_live_set_id_fkey", "concepts", "content_sets", ["live_set_id"], ["id"]
    )

    for table in VERSIONS:
        # Everyone who worked on a version, because none of them may approve it.
        op.add_column(table, sa.Column("contributors", postgresql.ARRAY(sa.Uuid()), nullable=True))
        op.execute(f"UPDATE {table} SET contributors = ARRAY[created_by]")  # noqa: S608
        op.alter_column(table, "contributors", nullable=False)
        # The review queue reads only drafts.
        op.create_index(
            f"ix_{table}_drafts",
            table,
            ["id"],
            postgresql_where=sa.text("status = 'draft'"),
        )

    op.create_table(
        "content_reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("note", sa.String(), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kind", "version_id"),
    )
    op.create_table(
        "live_set_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("concept_code", sa.String(), nullable=False),
        sa.Column("from_set", sa.String(), nullable=True),
        sa.Column("to_set", sa.String(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["concept_code"], ["concepts.code"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_live_set_changes_concept_code", "live_set_changes", ["concept_code"])


def downgrade() -> None:
    # This loses the record of who approved what, and which set is live.
    op.drop_table("live_set_changes")
    op.drop_table("content_reviews")
    for table in VERSIONS:
        op.drop_index(f"ix_{table}_drafts", table_name=table)
        op.drop_column(table, "contributors")
    op.drop_constraint("concepts_live_set_id_fkey", "concepts", type_="foreignkey")
    op.drop_column("concepts", "live_set_id")
