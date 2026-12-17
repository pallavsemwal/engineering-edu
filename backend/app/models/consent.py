import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Index, String
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class ConsentAction(StrEnum):
    APPROVED = "approved"
    WITHDRAWN = "withdrawn"


class ConsentEvent(SQLModel, table=True):
    """The logbook. The newest row for a student decides. The database refuses edits and deletes.

    Holds account IDs without foreign keys, so the record stays when an account is deleted.
    """

    __tablename__ = "consent_events"
    __table_args__ = (
        CheckConstraint("action IN ('approved', 'withdrawn')", name="consent_events_action"),
        Index("ix_consent_events_student_id_id", "student_id", "id"),
    )

    id: int | None = Field(default=None, primary_key=True)
    student_id: uuid.UUID
    actor_id: uuid.UUID  # the Guardian, or an adult student themselves
    action: ConsentAction = Field(sa_type=String)
    notice_version: str
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class ConsentRequest(SQLModel, table=True):
    """An email asking a Guardian to approve. Only the newest one for a student is open."""

    __tablename__ = "consent_requests"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    student_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", index=True)
    guardian_email: str | None  # cleared as soon as the link stops working
    token_hash: bytes | None = Field(default=None, unique=True)  # set when the email is sent
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))
    sent_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class GuardianLink(SQLModel, table=True):
    """One Guardian for each student. A Guardian can have several students."""

    __tablename__ = "guardian_links"

    student_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", primary_key=True)
    guardian_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", index=True)
