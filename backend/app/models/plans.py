import uuid
from datetime import UTC, date, datetime

from sqlalchemy import CheckConstraint, DateTime
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class PremiumAccess(SQLModel, table=True):
    """Until when a student has Premium. No row, or a time in the past, means Free."""

    __tablename__ = "premium_access"

    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", primary_key=True)
    ends_at: datetime = Field(sa_type=DateTime(timezone=True))


class PremiumChange(SQLModel, table=True):
    """The record of every change. Rows are only ever added.

    Holds account IDs without foreign keys, so the record stays when an account is deleted.
    """

    __tablename__ = "premium_changes"
    __table_args__ = (
        CheckConstraint("change IN ('granted', 'ended')", name="premium_changes_change"),
    )

    id: int | None = Field(default=None, primary_key=True)
    account_id: uuid.UUID = Field(index=True)
    change: str
    ends_on: date | None  # the last day, in India. None when it was ended early
    changed_by: uuid.UUID
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class FreeConceptChange(SQLModel, table=True):
    """The record of which Concepts were made free or Premium. Rows are only ever added."""

    __tablename__ = "free_concept_changes"

    id: int | None = Field(default=None, primary_key=True)
    concept_code: str = Field(foreign_key="concepts.code", index=True)
    free: bool
    changed_by: uuid.UUID  # no foreign key, so the record outlives the account
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
