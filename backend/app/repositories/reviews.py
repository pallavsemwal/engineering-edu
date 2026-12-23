import uuid
from dataclasses import dataclass
from typing import Any

import sqlalchemy
from sqlalchemy import func
from sqlmodel import Session, SQLModel, col, select

from app.models.content import (
    Concept,
    ConceptVersion,
    ContentKind,
    ContentReview,
    ContentSet,
    ContentStatus,
    LiveSetChange,
    Problem,
    ProblemVersion,
)

Version = ConceptVersion | ProblemVersion


@dataclass(frozen=True)
class Found:
    """A version of a Concept or Problem, and where it belongs."""

    version: Version
    code: str
    concept_code: str
    set_id: uuid.UUID
    set_name: str


class ReviewRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # Versions

    def find(
        self, kind: ContentKind, version_id: uuid.UUID, *, fresh: bool = False
    ) -> Found | None:
        table = ConceptVersion if kind == ContentKind.CONCEPTS else ProblemVersion
        statement = self._versions(kind).where(col(table.id) == version_id)
        if fresh:
            statement = statement.execution_options(populate_existing=True)
        row = self._session.execute(statement).first()
        return Found(*row) if row else None

    def list_versions(
        self,
        kind: ContentKind,
        *,
        status: ContentStatus,
        content_set: str | None,
        concept: str | None,
        after: uuid.UUID | None,
        limit: int,
    ) -> list[Found]:
        table = ConceptVersion if kind == ContentKind.CONCEPTS else ProblemVersion
        owner = ConceptVersion if kind == ContentKind.CONCEPTS else Problem
        statement = self._versions(kind).where(col(table.status) == status)
        if content_set is not None:
            statement = statement.where(col(ContentSet.name) == content_set)
        if concept is not None:
            statement = statement.where(col(owner.concept_code) == concept)
        if after is not None:
            statement = statement.where(col(table.id) > after)
        statement = statement.order_by(col(table.id)).limit(limit)
        return [Found(*row) for row in self._session.execute(statement)]

    def is_newest(self, version: Version) -> bool:
        if isinstance(version, ConceptVersion):
            statement = select(func.max(ConceptVersion.version)).where(
                col(ConceptVersion.content_set_id) == version.content_set_id,
                col(ConceptVersion.concept_code) == version.concept_code,
            )
        else:
            statement = select(func.max(ProblemVersion.version)).where(
                col(ProblemVersion.problem_id) == version.problem_id
            )
        return self._session.exec(statement).one() == version.version

    @staticmethod
    def _versions(kind: ContentKind) -> Any:
        place = (col(ContentSet.id), col(ContentSet.name))
        if kind == ContentKind.CONCEPTS:
            code = col(ConceptVersion.concept_code)
            return sqlalchemy.select(ConceptVersion, code, code, *place).join(
                ContentSet, col(ContentSet.id) == col(ConceptVersion.content_set_id)
            )
        return (
            sqlalchemy.select(ProblemVersion, col(Problem.code), col(Problem.concept_code), *place)
            .join(Problem, col(Problem.id) == col(ProblemVersion.problem_id))
            .join(ContentSet, col(ContentSet.id) == col(Problem.content_set_id))
        )

    # What is approved

    def approved_concept(self, set_id: uuid.UUID, concept_code: str) -> ConceptVersion | None:
        """The newest approved version in this set."""
        statement = (
            select(ConceptVersion)
            .where(
                col(ConceptVersion.content_set_id) == set_id,
                col(ConceptVersion.concept_code) == concept_code,
                col(ConceptVersion.status) == ContentStatus.APPROVED,
            )
            .order_by(col(ConceptVersion.version).desc())
            .limit(1)
        )
        return self._session.exec(statement).first()

    def approved_mistakes(self, set_id: uuid.UUID, concept_code: str) -> list[list[dict[str, Any]]]:
        """The Likely Mistakes of every approved Problem, in its newest approved version."""
        newest = (
            select(ProblemVersion.problem_id, func.max(ProblemVersion.version).label("version"))
            .join(Problem, col(Problem.id) == col(ProblemVersion.problem_id))
            .where(
                col(Problem.content_set_id) == set_id,
                col(Problem.concept_code) == concept_code,
                col(ProblemVersion.status) == ContentStatus.APPROVED,
            )
            .group_by(col(ProblemVersion.problem_id))
            .subquery()
        )
        statement = select(col(ProblemVersion.content)["misconceptions"]).join(
            newest,
            (col(ProblemVersion.problem_id) == newest.c.problem_id)
            & (col(ProblemVersion.version) == newest.c.version),
        )
        return list(self._session.execute(statement).scalars())

    # Reviews

    def list_reviews(self, kind: ContentKind, version_id: uuid.UUID) -> list[ContentReview]:
        """A version is decided once, so there is at most one."""
        statement = select(ContentReview).where(
            col(ContentReview.kind) == kind, col(ContentReview.version_id) == version_id
        )
        return list(self._session.exec(statement))

    # The live set

    def get_concept(self, code: str, *, lock: bool = False) -> Concept | None:
        return self._session.get(
            Concept, code, with_for_update=lock or None, populate_existing=lock
        )

    def sets_with_concept(self, concept_code: str) -> list[tuple[uuid.UUID, str, int]]:
        """Every set where this Concept is approved, with its number of approved Problems."""
        problems = (
            select(func.count(func.distinct(Problem.id)))
            .join(ProblemVersion, col(ProblemVersion.problem_id) == col(Problem.id))
            .where(
                col(Problem.content_set_id) == col(ContentSet.id),
                col(Problem.concept_code) == concept_code,
                col(ProblemVersion.status) == ContentStatus.APPROVED,
            )
            .correlate(ContentSet)
            .scalar_subquery()
        )
        approved = select(ConceptVersion.content_set_id).where(
            col(ConceptVersion.concept_code) == concept_code,
            col(ConceptVersion.status) == ContentStatus.APPROVED,
        )
        statement = (
            select(ContentSet.id, ContentSet.name, problems)
            .where(col(ContentSet.id).in_(approved))
            .order_by(col(ContentSet.name))
        )
        return [(row[0], row[1], row[2]) for row in self._session.execute(statement)]

    def list_live_changes(self, concept_code: str, *, limit: int) -> list[LiveSetChange]:
        """Newest first."""
        statement = (
            select(LiveSetChange)
            .where(col(LiveSetChange.concept_code) == concept_code)
            .order_by(col(LiveSetChange.id).desc())
            .limit(limit)
        )
        return list(self._session.exec(statement))

    def lock_set(self, set_id: uuid.UUID) -> None:
        """Imports and reviews in one set happen one at a time."""
        self._session.exec(
            select(ContentSet.id).where(col(ContentSet.id) == set_id).with_for_update()
        ).one()

    def add(self, row: SQLModel) -> None:
        self._session.add(row)

    def commit(self) -> None:
        self._session.commit()
