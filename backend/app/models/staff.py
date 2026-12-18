import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, String
from sqlmodel import Field, SQLModel


class Role(StrEnum):
    AUTHOR = "author"
    APPROVER = "approver"
    ADMIN = "admin"


class StaffRole(SQLModel, table=True):
    """A role someone has now. Having any role makes a person staff."""

    __tablename__ = "staff_roles"
    __table_args__ = (
        CheckConstraint("role IN ('author', 'approver', 'admin')", name="staff_roles_role"),
    )

    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", primary_key=True)
    role: Role = Field(sa_type=String, primary_key=True)


class StaffRoleChange(SQLModel, table=True):
    """The record of every change. Rows are only ever added.

    Holds account IDs without foreign keys, so the record stays when an account is deleted.
    """

    __tablename__ = "staff_role_changes"

    id: int | None = Field(default=None, primary_key=True)
    account_id: uuid.UUID
    role: Role = Field(sa_type=String)
    change: str  # given or removed
    changed_by: uuid.UUID | None  # None means the command line
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True)
    )
