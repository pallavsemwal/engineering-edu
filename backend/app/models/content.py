"""Content, organised as Subject, Unit, Chapter, Concept and Problem.

Concept codes are the fixed point (ADR-0007): progress attaches to them. What a Concept says and
its Problems belong to a Content Set, so they can be replaced.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class ContentStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


class ImportStatus(StrEnum):
    WAITING = "waiting"
    IMPORTED = "imported"
    REFUSED = "refused"  # the files have errors, and nothing was saved
    FAILED = "failed"  # our fault; the job tries again


class Subject(SQLModel, table=True):
    __tablename__ = "subjects"

    code: str = Field(primary_key=True)  # PHY
    name: str


class Unit(SQLModel, table=True):
    __tablename__ = "units"
    __table_args__ = (UniqueConstraint("subject_code", "name"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    subject_code: str = Field(foreign_key="subjects.code")
    name: str


class Chapter(SQLModel, table=True):
    __tablename__ = "chapters"

    code: str = Field(primary_key=True)  # PHY.ROT
    unit_id: uuid.UUID = Field(foreign_key="units.id", index=True)
    name: str


class Concept(SQLModel, table=True):
    __tablename__ = "concepts"

    code: str = Field(primary_key=True)  # PHY.ROT.TORQUE
    chapter_code: str = Field(foreign_key="chapters.code", index=True)


class ContentSet(SQLModel, table=True):
    __tablename__ = "content_sets"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(unique=True)
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class ConceptVersion(SQLModel, table=True):
    """What one Content Set says about a Concept: its name, prerequisites and Likely Mistakes."""

    __tablename__ = "concept_versions"
    __table_args__ = (
        UniqueConstraint("content_set_id", "concept_code", "version"),
        CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')", name="concept_versions_status"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    content_set_id: uuid.UUID = Field(foreign_key="content_sets.id")
    concept_code: str = Field(foreign_key="concepts.code", index=True)
    version: int
    status: ContentStatus = Field(default=ContentStatus.DRAFT, sa_type=String)
    content: dict[str, Any] = Field(sa_type=JSONB)
    created_by: uuid.UUID  # no foreign key, so content outlives its author's account
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class Problem(SQLModel, table=True):
    __tablename__ = "problems"
    __table_args__ = (UniqueConstraint("content_set_id", "code"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    content_set_id: uuid.UUID = Field(foreign_key="content_sets.id")
    code: str  # PHY-ROT-TORQUE-0001
    concept_code: str = Field(foreign_key="concepts.code", index=True)  # the Main Concept


class ProblemVersion(SQLModel, table=True):
    """Only a draft can change. An Attempt keeps the exact version it was made on."""

    __tablename__ = "problem_versions"
    __table_args__ = (
        UniqueConstraint("problem_id", "version"),
        CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')", name="problem_versions_status"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    problem_id: uuid.UUID = Field(foreign_key="problems.id")
    version: int
    status: ContentStatus = Field(default=ContentStatus.DRAFT, sa_type=String)
    type: str
    difficulty: int
    content: dict[str, Any] = Field(sa_type=JSONB)  # in the format of services/content/format.py
    created_by: uuid.UUID  # no foreign key, so content outlives its author's account
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class ContentImport(SQLModel, table=True):
    """One upload and its report."""

    __tablename__ = "content_imports"
    __table_args__ = (
        CheckConstraint(
            "status IN ('waiting', 'imported', 'refused', 'failed')", name="content_imports_status"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    content_set: str
    source: str
    unit: str | None  # for files that don't name one
    uploaded_by: uuid.UUID  # no foreign key, so the record stays when an account is deleted
    archive: bytes | None  # cleared when finished: the files can hold people's names
    status: ImportStatus = Field(default=ImportStatus.WAITING, sa_type=String)
    report: dict[str, Any] | None = Field(default=None, sa_type=JSONB)
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
