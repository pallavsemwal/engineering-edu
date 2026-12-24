import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, tuple_
from sqlmodel import Session, SQLModel, col, select

from app.models.accounts import Account
from app.models.attempts import Attempt, AttemptAnswer, AttemptStatus
from app.models.content import Concept, ContentStatus, Problem, ProblemVersion


class AttemptRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_account(self, account_id: uuid.UUID) -> None:
        """A student opens one Problem at a time, so two requests can't both start an Attempt."""
        self._session.exec(
            select(Account.id).where(col(Account.id) == account_id).with_for_update()
        ).one()

    def get(self, attempt_id: uuid.UUID, *, lock: bool = False) -> Attempt | None:
        return self._session.get(
            Attempt, attempt_id, with_for_update=lock or None, populate_existing=lock
        )

    def find_open(self, account_id: uuid.UUID, problem_code: str) -> Attempt | None:
        statement = (
            select(Attempt)
            .where(
                col(Attempt.account_id) == account_id,
                col(Attempt.problem_code) == problem_code,
                col(Attempt.status) == AttemptStatus.OPEN,
            )
            .with_for_update()
        )
        return self._session.exec(statement).first()

    def list_newest(
        self,
        account_id: uuid.UUID,
        *,
        open_since: datetime | None,
        after: uuid.UUID | None,
        limit: int,
    ) -> list[Attempt]:
        """With open_since, only open Attempts with work since then."""
        order = tuple_(col(Attempt.started_at), col(Attempt.id))
        statement = (
            select(Attempt)
            .where(col(Attempt.account_id) == account_id)
            .order_by(col(Attempt.started_at).desc(), col(Attempt.id).desc())
            .limit(limit)
        )
        if open_since is not None:
            statement = statement.where(
                col(Attempt.status) == AttemptStatus.OPEN,
                col(Attempt.last_active_at) > open_since,
            )
        if after is not None:
            place = (
                select(Attempt.started_at, Attempt.id)
                .where(col(Attempt.id) == after, col(Attempt.account_id) == account_id)
                .scalar_subquery()
            )
            statement = statement.where(order < place)
        return list(self._session.exec(statement))

    def live_problem(self, code: str) -> tuple[ProblemVersion, str] | None:
        """The newest approved version in the live Content Set, and its Concept."""
        statement = (
            select(ProblemVersion, Problem.concept_code)
            .join(Problem, col(Problem.id) == col(ProblemVersion.problem_id))
            .join(Concept, col(Concept.code) == col(Problem.concept_code))
            .where(
                col(Problem.code) == code,
                col(Problem.content_set_id) == col(Concept.live_set_id),
                col(ProblemVersion.status) == ContentStatus.APPROVED,
            )
            .order_by(col(ProblemVersion.version).desc())
            .limit(1)
        )
        row = self._session.exec(statement).first()
        return None if row is None else (row[0], row[1])

    def has_opened(self, account_id: uuid.UUID, problem_code: str) -> bool:
        statement = select(Attempt.id).where(
            col(Attempt.account_id) == account_id, col(Attempt.problem_code) == problem_code
        )
        return self._session.exec(statement.limit(1)).first() is not None

    def list_unseen(
        self,
        account_id: uuid.UUID,
        concept_codes: Sequence[str],
        *,
        difficulty: int,
        only_free: bool,
        limit: int,
    ) -> list[tuple[ProblemVersion, str]]:
        """Approved Problems they never opened, with their Concepts. Closest in difficulty first."""
        seen = select(Attempt.problem_code).where(col(Attempt.account_id) == account_id)
        newest = (
            select(func.max(ProblemVersion.version))
            .where(
                col(ProblemVersion.problem_id) == col(Problem.id),
                col(ProblemVersion.status) == ContentStatus.APPROVED,
            )
            .correlate(Problem)
            .scalar_subquery()
        )
        statement = (
            select(ProblemVersion, Problem.concept_code)
            .join(Problem, col(Problem.id) == col(ProblemVersion.problem_id))
            .join(Concept, col(Concept.code) == col(Problem.concept_code))
            .where(
                col(Problem.concept_code).in_(concept_codes),
                col(Problem.content_set_id) == col(Concept.live_set_id),
                col(ProblemVersion.version) == newest,
                col(Problem.code).not_in(seen),
            )
            .order_by(func.abs(col(ProblemVersion.difficulty) - difficulty), col(Problem.code))
            .limit(limit)
        )
        if only_free:
            statement = statement.where(col(Concept.is_free))
        return [(version, concept) for version, concept in self._session.exec(statement)]

    def get_version(self, version_id: uuid.UUID) -> ProblemVersion:
        return self._session.exec(
            select(ProblemVersion).where(col(ProblemVersion.id) == version_id)
        ).one()

    def find_answer(self, attempt_id: uuid.UUID, request_id: uuid.UUID) -> AttemptAnswer | None:
        statement = select(AttemptAnswer).where(
            col(AttemptAnswer.attempt_id) == attempt_id, col(AttemptAnswer.request_id) == request_id
        )
        return self._session.exec(statement).first()

    def list_answers(self, attempt_id: uuid.UUID, *, limit: int) -> list[AttemptAnswer]:
        """The latest ones, oldest first."""
        statement = (
            select(AttemptAnswer)
            .where(col(AttemptAnswer.attempt_id) == attempt_id)
            .order_by(col(AttemptAnswer.created_at).desc())
            .limit(limit)
        )
        return list(reversed(self._session.exec(statement).all()))

    def add(self, row: SQLModel) -> None:
        self._session.add(row)

    def flush(self) -> None:
        self._session.flush()

    def commit(self) -> None:
        self._session.commit()
