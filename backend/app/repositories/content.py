import uuid
from collections.abc import Collection
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, SQLModel, col, select

from app.models.content import (
    Chapter,
    Concept,
    ConceptVersion,
    ContentImport,
    ContentSet,
    Problem,
    ProblemVersion,
    Subject,
    Unit,
)


class ContentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # Uploads

    def get_import(self, import_id: uuid.UUID, *, lock: bool = False) -> ContentImport | None:
        return self._session.get(
            ContentImport, import_id, with_for_update=lock or None, populate_existing=lock
        )

    # Subjects, Units, Chapters and Concepts, shared by every Content Set

    def subject_names(self, codes: Collection[str]) -> dict[str, str]:
        statement = select(Subject).where(col(Subject.code).in_(codes))
        return {subject.code: subject.name for subject in self._session.exec(statement)}

    def chapter_places(self, codes: Collection[str]) -> dict[str, tuple[str, str]]:
        """The name of each Chapter and of its Unit."""
        statement = (
            select(Chapter, Unit)
            .join(Unit, col(Unit.id) == col(Chapter.unit_id))
            .where(col(Chapter.code).in_(codes))
        )
        return {
            chapter.code: (chapter.name, unit.name)
            for chapter, unit in self._session.exec(statement)
        }

    def existing_concepts(self, codes: Collection[str]) -> set[str]:
        return set(self._session.exec(select(Concept.code).where(col(Concept.code).in_(codes))))

    def save_subject(self, code: str, name: str) -> None:
        self._insert_if_new(Subject, code=code, name=name)

    def save_chapter(self, code: str, name: str, *, subject_code: str, unit: str) -> None:
        self._insert_if_new(Unit, id=uuid.uuid4(), subject_code=subject_code, name=unit)
        unit_id = self._session.exec(
            select(Unit.id).where(col(Unit.subject_code) == subject_code, col(Unit.name) == unit)
        ).one()
        self._insert_if_new(Chapter, code=code, name=name, unit_id=unit_id)

    def save_concept(self, code: str, *, chapter_code: str) -> None:
        self._insert_if_new(Concept, code=code, chapter_code=chapter_code)

    # What each Content Set holds

    def lock_set(self, name: str) -> uuid.UUID:
        """Create the set if it's new. Another import into it waits until we finish."""
        self._insert_if_new(ContentSet, **ContentSet(name=name).model_dump())
        statement = select(ContentSet.id).where(col(ContentSet.name) == name).with_for_update()
        return self._session.exec(statement).one()

    def newest_concepts(self, set_id: uuid.UUID, codes: Collection[str]) -> list[ConceptVersion]:
        """The newest version of each, newest last."""
        statement = (
            select(ConceptVersion)
            .where(
                col(ConceptVersion.content_set_id) == set_id,
                col(ConceptVersion.concept_code).in_(codes),
            )
            .order_by(col(ConceptVersion.version))
        )
        return list(self._session.exec(statement))

    def problems(self, set_id: uuid.UUID, codes: Collection[str]) -> list[Problem]:
        statement = select(Problem).where(
            col(Problem.content_set_id) == set_id, col(Problem.code).in_(codes)
        )
        return list(self._session.exec(statement))

    def problem_versions(self, problem_ids: Collection[uuid.UUID]) -> list[ProblemVersion]:
        """Oldest first."""
        statement = (
            select(ProblemVersion)
            .where(col(ProblemVersion.problem_id).in_(problem_ids))
            .order_by(col(ProblemVersion.version))
        )
        return list(self._session.exec(statement))

    def add(self, *rows: SQLModel) -> None:
        self._session.add_all(rows)
        self._session.flush()

    def undo_on_error(self) -> AbstractContextManager[Any]:
        """If the block raises, only what it did is undone. Locks taken before it are kept."""
        return self._session.begin_nested()

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()

    def _insert_if_new(self, table: type[SQLModel], **values: Any) -> None:
        self._session.execute(insert(table).values(**values).on_conflict_do_nothing())
