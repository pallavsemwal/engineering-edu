import uuid
from datetime import datetime

from sqlalchemy import and_, func, or_, tuple_, update
from sqlmodel import Session, SQLModel, col, select

from app.models.accounts import Account
from app.models.attempts import Attempt
from app.models.content import ConceptVersion, ContentStatus, Problem, ProblemVersion
from app.models.tutor import TurnStatus, TutorConversation, TutorTurn


class TutorRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find_conversation(self, attempt_id: uuid.UUID) -> TutorConversation | None:
        return self._session.exec(
            select(TutorConversation).where(col(TutorConversation.attempt_id) == attempt_id)
        ).first()

    def find_turn(self, conversation_id: uuid.UUID, request_id: uuid.UUID) -> TutorTurn | None:
        return self._session.exec(
            select(TutorTurn).where(
                col(TutorTurn.conversation_id) == conversation_id,
                col(TutorTurn.request_id) == request_id,
            )
        ).first()

    def find_writing(self, conversation_id: uuid.UUID) -> TutorTurn | None:
        return self._session.exec(
            select(TutorTurn).where(
                col(TutorTurn.conversation_id) == conversation_id,
                col(TutorTurn.status) == TurnStatus.WRITING,
            )
        ).first()

    def list_newest(
        self,
        conversation_id: uuid.UUID,
        *,
        limit: int,
        after: uuid.UUID | None = None,
        only_answered: bool = False,
    ) -> list[TutorTurn]:
        order = tuple_(col(TutorTurn.created_at), col(TutorTurn.id))
        statement = (
            select(TutorTurn)
            .where(col(TutorTurn.conversation_id) == conversation_id)
            .order_by(col(TutorTurn.created_at).desc(), col(TutorTurn.id).desc())
            .limit(limit)
        )
        if only_answered:
            statement = statement.where(col(TutorTurn.reply) != "")
        if after is not None:
            last = select(col(TutorTurn.created_at), col(TutorTurn.id)).where(
                col(TutorTurn.id) == after,
                col(TutorTurn.conversation_id) == conversation_id,
            )
            statement = statement.where(order < last.scalar_subquery())
        return list(self._session.exec(statement))

    def get_concept(self, version: ProblemVersion, concept_code: str) -> ConceptVersion:
        """What the Problem's own Content Set says about its Concept."""
        statement = (
            select(ConceptVersion)
            .join(Problem, col(Problem.content_set_id) == col(ConceptVersion.content_set_id))
            .where(
                col(Problem.id) == version.problem_id,
                col(ConceptVersion.concept_code) == concept_code,
                col(ConceptVersion.status) == ContentStatus.APPROVED,
            )
            .order_by(col(ConceptVersion.version).desc())
            .limit(1)
        )
        return self._session.exec(statement).one()

    def find_before(self, attempt: Attempt) -> Attempt | None:
        """Their last Attempt on this Concept, or the one that offered this Problem."""
        offered_it = (
            select(TutorConversation.attempt_id)
            .join(TutorTurn, col(TutorTurn.conversation_id) == col(TutorConversation.id))
            .where(
                col(TutorTurn.account_id) == attempt.account_id,
                col(TutorTurn.fresh_problem)["code"].astext == attempt.problem_code,
            )
        )
        statement = (
            select(Attempt)
            .where(
                col(Attempt.account_id) == attempt.account_id,
                col(Attempt.started_at) < attempt.started_at,
                or_(
                    col(Attempt.concept_code) == attempt.concept_code,
                    col(Attempt.id).in_(offered_it),
                ),
            )
            .order_by(col(Attempt.started_at).desc())
            .limit(1)
        )
        return self._session.exec(statement).first()

    def list_mistakes(self, attempt_id: uuid.UUID) -> list[str]:
        """The codes of the Likely Mistakes the tutor suspected during this Attempt."""
        statement = (
            select(TutorTurn.mistake)
            .join(TutorConversation, col(TutorConversation.id) == col(TutorTurn.conversation_id))
            .where(
                col(TutorConversation.attempt_id) == attempt_id, col(TutorTurn.mistake).is_not(None)
            )
            .distinct()
        )
        return [code for code in self._session.exec(statement) if code]

    def lock_replies(self, account_id: uuid.UUID) -> None:
        """Messages from one student wait for each other here, until this transaction ends.

        Locking the account's row instead could deadlock with deleting the account.
        """
        key = func.hashtextextended(f"tutor-replies:{account_id}", 0)
        self._session.exec(select(func.pg_advisory_xact_lock(key)))

    def count_replies(
        self, account_id: uuid.UUID, *, since: datetime, writing_since: datetime, partial: bool
    ) -> int:
        """Finished ones and those still being written. Partial ones failed after a start."""
        counted = [
            col(TutorTurn.status) == TurnStatus.DONE,
            and_(
                col(TutorTurn.status) == TurnStatus.WRITING,
                col(TutorTurn.created_at) > writing_since,
            ),
        ]
        if partial:
            shown = or_(
                col(TutorTurn.reply) != "",
                col(TutorTurn.hint).is_not(None),
                col(TutorTurn.fresh_problem).is_not(None),
            )
            counted.append(and_(col(TutorTurn.status) == TurnStatus.FAILED, shown))
        return self._session.exec(
            select(func.count())
            .select_from(TutorTurn)
            .where(
                col(TutorTurn.account_id) == account_id,
                col(TutorTurn.created_at) >= since,
                or_(*counted),
            )
        ).one()

    def get_name(self, account_id: uuid.UUID) -> str:
        return self._session.exec(select(Account.name).where(col(Account.id) == account_id)).one()

    def get_turn(self, turn_id: uuid.UUID) -> TutorTurn | None:
        return self._session.get(TutorTurn, turn_id)

    def finish(self, turn_id: uuid.UUID, status: TurnStatus, reply: str) -> None:
        """Does nothing if the turn was given up on, or deleted with the account."""
        self._session.exec(
            update(TutorTurn)
            .where(col(TutorTurn.id) == turn_id, col(TutorTurn.status) == TurnStatus.WRITING)
            .values(status=status, reply=reply)
        )

    def add(self, row: SQLModel) -> None:
        self._session.add(row)

    def flush(self) -> None:
        self._session.flush()

    def commit(self) -> None:
        self._session.commit()
