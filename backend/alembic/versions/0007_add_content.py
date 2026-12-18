"""Add content and Content Sets

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The fixed structure, shared by every Content Set.
    op.create_table(
        "subjects",
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "units",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("subject_code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["subject_code"], ["subjects.code"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("subject_code", "name"),
    )
    op.create_table(
        "chapters",
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["unit_id"], ["units.id"]),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_index("ix_chapters_unit_id", "chapters", ["unit_id"])
    op.create_table(
        "concepts",
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("chapter_code", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["chapter_code"], ["chapters.code"]),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_index("ix_concepts_chapter_code", "concepts", ["chapter_code"])

    # What each Content Set holds.
    op.create_table(
        "content_sets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "concept_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("content_set_id", sa.Uuid(), nullable=False),
        sa.Column("concept_code", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')", name="concept_versions_status"
        ),
        sa.ForeignKeyConstraint(["concept_code"], ["concepts.code"]),
        sa.ForeignKeyConstraint(["content_set_id"], ["content_sets.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("content_set_id", "concept_code", "version"),
    )
    op.create_index("ix_concept_versions_concept_code", "concept_versions", ["concept_code"])
    op.create_table(
        "problems",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("content_set_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("concept_code", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["concept_code"], ["concepts.code"]),
        sa.ForeignKeyConstraint(["content_set_id"], ["content_sets.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("content_set_id", "code"),
    )
    op.create_index("ix_problems_concept_code", "problems", ["concept_code"])
    op.create_table(
        "problem_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("problem_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')", name="problem_versions_status"
        ),
        sa.ForeignKeyConstraint(["problem_id"], ["problems.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("problem_id", "version"),
    )

    # Uploads and their reports. The archive is cleared once an import finishes.
    op.create_table(
        "content_imports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("content_set", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("unit", sa.String(), nullable=True),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("archive", sa.LargeBinary(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("report", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('waiting', 'imported', 'refused', 'failed')", name="content_imports_status"
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    # This deletes all content. Export it first if it matters.
    for table in (
        "content_imports",
        "problem_versions",
        "problems",
        "concept_versions",
        "content_sets",
        "concepts",
        "chapters",
        "units",
        "subjects",
    ):
        op.drop_table(table)
