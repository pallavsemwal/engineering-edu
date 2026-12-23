"""What the public may see. A Concept is visible once it has a live Content Set.

Nothing here selects a whole row of content, so answers and Hints can't slip out.
"""

from typing import Any

from sqlalchemy import Float, func, select
from sqlmodel import Session, col

from app.models.content import (
    Chapter,
    Concept,
    ConceptVersion,
    ContentStatus,
    Problem,
    ProblemVersion,
    Subject,
    Unit,
)

Row = dict[str, Any]


class CatalogueRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def chapters(self) -> list[Row]:
        """Every Chapter with something to show. A whole syllabus has about a hundred."""
        statement: Any = (
            select(
                col(Chapter.code).label("code"),
                col(Chapter.name).label("name"),
                col(Unit.name).label("unit"),
                col(Subject.name).label("subject"),
                func.count(col(Concept.code)).label("concepts"),
            )
            .join(Unit, col(Unit.id) == col(Chapter.unit_id))
            .join(Subject, col(Subject.code) == col(Unit.subject_code))
            .join(Concept, col(Concept.chapter_code) == col(Chapter.code))
            .where(col(Concept.live_set_id).is_not(None))
            .group_by(col(Chapter.code), col(Unit.name), col(Subject.name))
        )
        return self._rows(statement)

    def concepts(self, chapter_code: str) -> list[Row]:
        """The visible Concepts of one Chapter."""
        newest = (
            select(func.max(ConceptVersion.version))
            .where(
                col(ConceptVersion.content_set_id) == col(Concept.live_set_id),
                col(ConceptVersion.concept_code) == col(Concept.code),
                col(ConceptVersion.status) == ContentStatus.APPROVED,
            )
            .correlate(Concept)
            .scalar_subquery()
        )
        problems = (
            select(func.count(func.distinct(Problem.id)))
            .join(ProblemVersion, col(ProblemVersion.problem_id) == col(Problem.id))
            .where(
                col(Problem.content_set_id) == col(Concept.live_set_id),
                col(Problem.concept_code) == col(Concept.code),
                col(ProblemVersion.status) == ContentStatus.APPROVED,
            )
            .correlate(Concept)
            .scalar_subquery()
        )
        statement: Any = (
            select(
                col(Concept.code).label("code"),
                col(ConceptVersion.content)["name"].astext.label("name"),
                problems.label("problems"),
                col(Concept.is_free).label("free"),
            )
            .join(
                ConceptVersion,
                (col(ConceptVersion.content_set_id) == col(Concept.live_set_id))
                & (col(ConceptVersion.concept_code) == col(Concept.code))
                & (col(ConceptVersion.version) == newest),
            )
            .where(col(Concept.chapter_code) == chapter_code)
        )
        return self._rows(statement)

    def is_visible(self, concept_code: str) -> bool:
        concept = self._session.get(Concept, concept_code)
        return concept is not None and concept.live_set_id is not None

    def problems(self, concept_code: str) -> list[Row]:
        """The approved Problems of one Concept, in its live set. Expect a few hundred at most."""
        newest = (
            select(func.max(ProblemVersion.version))
            .where(
                col(ProblemVersion.problem_id) == col(Problem.id),
                col(ProblemVersion.status) == ContentStatus.APPROVED,
            )
            .correlate(Problem)
            .scalar_subquery()
        )
        statement: Any = (
            select(
                col(Problem.code).label("code"),
                col(ProblemVersion.type).label("type"),
                col(ProblemVersion.difficulty).label("difficulty"),
                col(ProblemVersion.content)["estimated_minutes"]
                .astext.cast(Float)
                .label("estimated_minutes"),
            )
            .join(Concept, col(Concept.code) == col(Problem.concept_code))
            .join(
                ProblemVersion,
                (col(ProblemVersion.problem_id) == col(Problem.id))
                & (col(ProblemVersion.version) == newest),
            )
            .where(
                col(Problem.concept_code) == concept_code,
                col(Problem.content_set_id) == col(Concept.live_set_id),
            )
        )
        return self._rows(statement)

    def _rows(self, statement: Any) -> list[Row]:
        rows = [dict(row) for row in self._session.execute(statement).mappings()]
        return sorted(rows, key=lambda row: str(row["code"]))
