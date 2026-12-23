"""Conversations with the tutor. All of it goes when the account is deleted."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Index, String, UniqueConstraint, text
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
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", index=True)
    conversation_id: uuid.UUID = Field(foreign_key="tutor_conversations.id", ondelete="CASCADE")
    request_id: uuid.UUID  # chosen by the app, so sending a message again changes nothing
    text: str
    reply: str = ""
    # Can still say writing after a crash. Ask services/tutor/conversation.py for the real one.
    status: TurnStatus = Field(default=TurnStatus.WRITING, sa_type=String)
    # Indexed for deleting old messages.
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True), index=True)
