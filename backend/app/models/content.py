"""Content, organised as Subject, Unit, Chapter, Concept and Problem.

Concept codes are the fixed point (ADR-0007): progress attaches to them. What a Concept says and
its Problems belong to a Content Set, so they can be replaced.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, UniqueConstraint, Uuid, false, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class ContentStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


class ContentKind(StrEnum):
    CONCEPTS = "concepts"
    PROBLEMS = "problems"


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
    # The Content Set students see. Set only once the Concept is approved in it.
    live_set_id: uuid.UUID | None = Field(default=None, foreign_key="content_sets.id")
    # Whether students on Free can use it. About the Concept, so it stays when content is replaced.
    is_free: bool = Field(default=False, sa_column_kwargs={"server_default": false()})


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
        Index("ix_concept_versions_drafts", "id", postgresql_where=text("status = 'draft'")),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    content_set_id: uuid.UUID = Field(foreign_key="content_sets.id")
    concept_code: str = Field(foreign_key="concepts.code", index=True)
    version: int
    status: ContentStatus = Field(default=ContentStatus.DRAFT, sa_type=String)
    content: dict[str, Any] = Field(sa_type=JSONB)
    created_by: uuid.UUID  # no foreign key, so content outlives its author's account
    contributors: list[uuid.UUID] = Field(sa_type=ARRAY(Uuid))  # none of them may approve it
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
        Index("ix_problem_versions_drafts", "id", postgresql_where=text("status = 'draft'")),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    problem_id: uuid.UUID = Field(foreign_key="problems.id")
    version: int
    status: ContentStatus = Field(default=ContentStatus.DRAFT, sa_type=String)
    type: str
    difficulty: int
    content: dict[str, Any] = Field(sa_type=JSONB)  # in the format of services/content/format.py
    # Where each image in `content` is stored: the author's file name, then ours.
    images: dict[str, str] = Field(
        default_factory=dict, sa_type=JSONB, sa_column_kwargs={"server_default": text("'{}'")}
    )
    created_by: uuid.UUID  # no foreign key, so content outlives its author's account
    contributors: list[uuid.UUID] = Field(sa_type=ARRAY(Uuid))  # none of them may approve it
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class ContentReview(SQLModel, table=True):
    """The record of every decision. Rows are only ever added, one for each version."""

    __tablename__ = "content_reviews"
    __table_args__ = (UniqueConstraint("kind", "version_id"),)

    id: int | None = Field(default=None, primary_key=True)
    kind: ContentKind = Field(sa_type=String)
    version_id: uuid.UUID
    code: str
    version: int
    decision: ContentStatus = Field(sa_type=String)
    note: str
    reviewed_by: uuid.UUID
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


class LiveSetChange(SQLModel, table=True):
    """The record of every switch. Rows are only ever added."""

    __tablename__ = "live_set_changes"

    id: int | None = Field(default=None, primary_key=True)
    concept_code: str = Field(foreign_key="concepts.code", index=True)
    from_set: str | None
    to_set: str
    changed_by: uuid.UUID
    created_at: datetime = Field(default_factory=_now, sa_type=DateTime(timezone=True))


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
