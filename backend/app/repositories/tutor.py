import uuid

from sqlalchemy import tuple_, update
from sqlmodel import Session, SQLModel, col, select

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
