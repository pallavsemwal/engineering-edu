"""A student's work on Problems. All of it goes when the account is deleted."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    String,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class AttemptStatus(StrEnum):
    OPEN = "open"
    SOLVED = "solved"
    READ_ONLY = "read_only"  # nobody worked on it for some time


class Result(StrEnum):
    CORRECT = "correct"
    PARTLY_RIGHT = "partly_right"
    WRONG = "wrong"


class Attempt(SQLModel, table=True):
    __tablename__ = "attempts"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'solved', 'read_only')", name="attempts_status"),
        # One open Attempt for each Problem, even if two devices start at once.
        Index(
            "ix_attempts_one_open",
            "account_id",
            "problem_code",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_attempts_newest", "account_id", "started_at", "id"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE")
    problem_version_id: uuid.UUID = Field(foreign_key="problem_versions.id")
    problem_code: str
    concept_code: str = Field(foreign_key="concepts.code")
    # Can still say open after too long without work. Ask services/attempts.py for the real one.
    status: AttemptStatus = Field(default=AttemptStatus.OPEN, sa_type=String)
    working: str = ""
    fresh: bool = True  # the student had never opened this Problem before
    # Set by any help, and never cleared. A solve with help is an Assisted Solve.
    assisted: bool = Field(default=False, sa_column_kwargs={"server_default": false()})
    hints_unlocked: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    # Answers after the last Hint that the solution needs.
    tries_since_hint: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    solution_opened: bool = Field(default=False, sa_column_kwargs={"server_default": false()})
    started_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
    last_active_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class AttemptAnswer(SQLModel, table=True):
    __tablename__ = "attempt_answers"
    __table_args__ = (
        UniqueConstraint("attempt_id", "request_id"),
        CheckConstraint(
            "result IN ('correct', 'partly_right', 'wrong')", name="attempt_answers_result"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", index=True)
    attempt_id: uuid.UUID = Field(foreign_key="attempts.id", ondelete="CASCADE")
    request_id: uuid.UUID  # chosen by the app, so sending an answer again changes nothing
    number: str | None  # as the student wrote it
    options: list[str] | None = Field(default=None, sa_type=JSONB(none_as_null=True))
    result: Result = Field(sa_type=String)
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class SessionEvent(SQLModel, table=True):
    """Everything a student did, in order. Never holds what they wrote in their working."""

    __tablename__ = "session_events"

    id: int | None = Field(
        default=None, sa_column_args=(Identity(),), sa_type=BigInteger, primary_key=True
    )
    account_id: uuid.UUID = Field(foreign_key="accounts.id", ondelete="CASCADE", index=True)
    attempt_id: uuid.UUID = Field(index=True)
    type: str
    details: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB)
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
