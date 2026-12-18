import uuid
from datetime import UTC, date, datetime

from sqlalchemy import DateTime, Index, text
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class Account(SQLModel, table=True):
    """A person who signs in. Holds personal data, so it is deleted with the account."""

    __tablename__ = "accounts"
    __table_args__ = (Index("ix_accounts_lower_email", text("lower(email)")),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    google_id: str = Field(unique=True)  # identifies the person; an email address can change hands
    email: str
    name: str
    date_of_birth: date | None = None
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class SignInSession(SQLModel, table=True):
    """One signed-in device. Stores a hash, so a leaked table can't be used to sign in."""

    __tablename__ = "sign_in_sessions"

    token_hash: bytes = Field(primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", index=True)
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))
