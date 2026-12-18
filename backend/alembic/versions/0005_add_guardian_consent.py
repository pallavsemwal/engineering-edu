"""Add guardian consent

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "consent_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("notice_version", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action IN ('approved', 'withdrawn')", name="consent_events_action"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_consent_events_student_id_id", "consent_events", ["student_id", "id"])
    # Consent records are proof, so the database itself refuses to change them.
    op.execute("""
        CREATE FUNCTION refuse_consent_event_changes() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'consent_events can only be added to';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER consent_events_are_permanent
        BEFORE UPDATE OR DELETE OR TRUNCATE ON consent_events
        FOR EACH STATEMENT EXECUTE FUNCTION refuse_consent_event_changes()
    """)
    op.create_table(
        "consent_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("guardian_email", sa.String(), nullable=True),
        sa.Column("token_hash", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["student_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_consent_requests_student_id", "consent_requests", ["student_id"])
    op.create_table(
        "guardian_links",
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("guardian_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["guardian_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("student_id"),
    )
    op.create_index("ix_guardian_links_guardian_id", "guardian_links", ["guardian_id"])


def downgrade() -> None:
    op.drop_table("guardian_links")
    op.drop_table("consent_requests")
    op.drop_table("consent_events")
    op.execute("DROP FUNCTION refuse_consent_event_changes()")
