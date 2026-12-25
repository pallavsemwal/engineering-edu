"""Conversations with the tutor. All of it goes when the account is deleted."""

import uuid
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class TurnStatus(StrEnum):
    WRITING = "writing"
    DONE = "done"
    FAILED = "failed"


class TutorConversation(SQLModel, table=True):
    __tablename__ = "tutor_conversations"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", index=True)
    attempt_id: uuid.UUID = Field(foreign_key="attempts.id", ondelete="CASCADE", unique=True)
    started_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class TutorTurn(SQLModel, table=True):
    """What the student wrote and the reply they received."""

    __tablename__ = "tutor_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "request_id"),
        CheckConstraint("status IN ('writing', 'done', 'failed')", name="tutor_turns_status"),
        # One reply at a time, even if two messages arrive at once.
        Index(
            "ix_tutor_turns_one_writing",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'writing'"),
        ),
        Index("ix_tutor_turns_newest", "conversation_id", "created_at", "id"),
        Index("ix_tutor_turns_by_day", "account_id", "created_at"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE")
    conversation_id: uuid.UUID = Field(foreign_key="tutor_conversations.id", ondelete="CASCADE")
    request_id: uuid.UUID  # chosen by the app, so sending a message again changes nothing
    text: str
    reply: str = ""
    # Can still say writing after a crash. Ask services/tutor/conversation.py for the real one.
    status: TurnStatus = Field(default=TurnStatus.WRITING, sa_type=String)
    action: str | None = None  # what the AI chose to do, once it has chosen
    mistake: str | None = None  # the code of the Likely Mistake it suspected
    hint: int | None = None  # the number of the Hint it unlocked
    fresh_problem: dict[str, Any] | None = Field(default=None, sa_type=JSONB(none_as_null=True))
    # Indexed for deleting old messages.
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True), index=True)


class UnlistedMistake(SQLModel, table=True):
    """A mistake the content team hasn't listed. Never says whose it was, or when exactly."""

    __tablename__ = "unlisted_mistakes"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    problem_version_id: uuid.UUID = Field(foreign_key="problem_versions.id")
    concept_code: str = Field(foreign_key="concepts.code", index=True)
    description: str
    noticed_on: date
