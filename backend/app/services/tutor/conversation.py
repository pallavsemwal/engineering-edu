"""One conversation for each Attempt, kept in our own tables (ADR-0008)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.llm.gateway import Message
from app.models.attempts import AttemptStatus
from app.models.tutor import TurnStatus, TutorConversation, TutorTurn
from app.repositories.attempts import AttemptRepository
from app.repositories.plans import PlanRepository
from app.repositories.tutor import TutorRepository
from app.services import attempts as attempt_service
from app.services.attempt_rules import HINT_KINDS, is_solution_unlocked, status_of
from app.services.tutor.answer_check import AnswerCheck
from app.services.tutor.briefing import write_briefing

# A crash can't mark its turn as failed, so it counts as failed this long after its time limit.
CRASH_MARGIN_SECONDS = 15


class StillWriting(Exception):
    """The tutor hasn't finished its last reply."""


class RequestReused(Exception):
    """The same request ID came with a different message."""


@dataclass(frozen=True)
class NewTurn:
    """Everything needed to write a reply without the database."""

    id: uuid.UUID
    attempt_id: uuid.UUID
    instructions: str
    messages: list[Message]
    check: AnswerCheck | None  # none once the solution is unlocked
    hints_left: bool


@dataclass(frozen=True)
class SavedTurn:
    """This message was sent before."""

    id: uuid.UUID
    reply: str
    failed: bool
    assisted: bool


def read_conversation(
    tutor: TutorRepository,
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    *,
    after: uuid.UUID | None,
    limit: int,
) -> list[TutorTurn]:
    """Newest first. Empty until the student has said something."""
    attempt_service.find_own(attempts, plans, student_id, attempt_id)
    conversation = tutor.find_conversation(attempt_id)
    if conversation is None:
        return []
    return tutor.list_newest(conversation.id, after=after, limit=limit)


def begin_turn(
    tutor: TutorRepository,
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    *,
    request_id: uuid.UUID,
    text: str,
) -> NewTurn | SavedTurn:
    """Save the student's message, and gather what the AI may see."""
    # The lock also makes messages to one conversation wait for each other here.
    attempt = attempt_service.find_own(attempts, plans, student_id, attempt_id, lock=True)
    conversation = tutor.find_conversation(attempt_id)
    if conversation is None:
        conversation = TutorConversation(account_id=student_id, attempt_id=attempt_id)
        tutor.add(conversation)
        tutor.flush()
    turn = tutor.find_turn(conversation.id, request_id)
    if turn is not None:
        if turn.text != text:
            raise RequestReused
        if turn.reply:
            failed = turn.status == TurnStatus.FAILED
            return SavedTurn(turn.id, turn.reply, failed=failed, assisted=attempt.assisted)
    if status_of(attempt) == AttemptStatus.READ_ONLY:
        raise attempt_service.NotOpen
    writing = tutor.find_writing(conversation.id)
    if writing is not None:
        if status_of_turn(writing) == TurnStatus.WRITING:
            raise StillWriting
        writing.status = TurnStatus.FAILED
        tutor.flush()  # before the new one, because only one can be writing
    if turn is None:
        turn = TutorTurn(
            account_id=student_id,
            conversation_id=conversation.id,
            request_id=request_id,
            text=text,
        )
    turn.status, turn.created_at = TurnStatus.WRITING, datetime.now(UTC)
    tutor.add(turn)

    past = tutor.list_newest(
        conversation.id, limit=settings.tutor_turns_remembered, only_answered=True
    )
    past.reverse()
    opened = attempt_service.open_for(attempts, attempt)
    concept = tutor.get_concept(opened.version, attempt.concept_code)
    unlocked = is_solution_unlocked(attempt)
    own_words = [attempt.working, *(each.text for each in past), text]
    new = NewTurn(
        id=turn.id,
        attempt_id=attempt_id,
        instructions=write_briefing(opened, concept.content, solution_unlocked=unlocked),
        messages=_messages(past, text),
        check=None if unlocked else AnswerCheck(opened, own_words),
        hints_left=attempt.hints_unlocked < len(HINT_KINDS),
    )
    tutor.commit()
    return new


def record_help(attempts: AttemptRepository, attempt_id: uuid.UUID) -> None:
    """Before the first sentence is sent, so that help can't be missed."""
    attempt_service.record_tutor_reply(attempts, attempt_id)
    attempts.commit()


def finish_turn(
    tutor: TutorRepository, attempts: AttemptRepository, turn: NewTurn, reply: str, *, failed: bool
) -> bool:
    """Save the reply. Says whether the Attempt has now had help."""
    tutor.finish(turn.id, TurnStatus.FAILED if failed else TurnStatus.DONE, reply)
    attempt = attempts.get(turn.attempt_id)
    assisted = attempt is not None and attempt.assisted
    tutor.commit()
    return assisted


def status_of_turn(turn: TutorTurn) -> TurnStatus:
    limit = timedelta(seconds=settings.tutor_reply_seconds + CRASH_MARGIN_SECONDS)
    if turn.status == TurnStatus.WRITING and turn.created_at <= datetime.now(UTC) - limit:
        return TurnStatus.FAILED
    return TurnStatus(turn.status)


def _messages(past: Sequence[TutorTurn], text: str) -> list[Message]:
    messages = []
    for turn in past:
        messages += [Message("user", turn.text), Message("assistant", turn.reply)]
    return [*messages, Message("user", text)]
