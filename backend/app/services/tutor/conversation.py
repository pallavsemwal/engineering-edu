"""One conversation for each Attempt, kept in our own tables (ADR-0008)."""

import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from app.core.config import settings
from app.llm.gateway import Message
from app.models.attempts import Attempt, AttemptStatus
from app.models.tutor import TurnStatus, TutorConversation, TutorTurn, UnlistedMistake
from app.repositories.attempts import AttemptRepository
from app.repositories.plans import PlanRepository
from app.repositories.tutor import TutorRepository
from app.services import attempts as attempt_service
from app.services.accounts import today_in_india
from app.services.attempt_rules import (
    HINT_KINDS,
    is_solution_unlocked,
    offers_fresh_problem,
    solve_of,
    status_of,
)
from app.services.attempts import Hint, OpenedAttempt
from app.services.plans import premium_until
from app.services.tutor.allowance import Allowance, allowance_of, given_up_before
from app.services.tutor.answer_check import AnswerCheck
from app.services.tutor.briefing import Before, decide_briefing, write_briefing
from app.services.tutor.choice import Choice, Options, is_impersonal, options_for
from app.services.tutor.events import Finished, FreshProblemOffered, HintShown, Offer, Shown

PROBLEMS_LISTED = 5  # that the AI can offer
EARLIER_LISTED = 2  # of those, from Concepts that come first


class StillWriting(Exception):
    """The tutor hasn't finished its last reply."""


class RequestReused(Exception):
    """The same request ID came with a different message."""


class NoRepliesLeft(Exception):
    def __init__(self, allowance: Allowance) -> None:
        super().__init__()
        self.allowance = allowance


@dataclass(frozen=True)
class NewTurn:
    """Everything needed to decide without the database."""

    id: uuid.UUID
    student_id: uuid.UUID
    attempt_id: uuid.UUID
    messages: list[Message]
    instructions: str  # for the AI that decides
    options: Options


@dataclass(frozen=True)
class NextStep:
    """What was done, and everything needed to write about it without the database."""

    shown: Shown | None
    instructions: str  # for the AI that writes
    check: AnswerCheck | None  # none once the solution is unlocked
    hints_left: bool


@dataclass(frozen=True)
class SavedTurn:
    """This message was sent before."""

    id: uuid.UUID
    shown: Shown | None
    reply: str
    failed: bool
    assisted: bool
    replies: Allowance


@dataclass(frozen=True)
class Conversation:
    turns: list[TutorTurn]  # newest first, and none until the student has said something
    hints: list[Hint]  # the unlocked ones, for the turns that unlocked them
    replies: Allowance


def read_conversation(
    tutor: TutorRepository,
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    *,
    after: uuid.UUID | None,
    limit: int,
) -> Conversation:
    attempt = attempt_service.find_own(attempts, plans, student_id, attempt_id)
    replies = allowance_of(tutor, plans, student_id)
    conversation = tutor.find_conversation(attempt_id)
    if conversation is None:
        return Conversation([], [], replies)
    turns = tutor.list_newest(conversation.id, after=after, limit=limit)
    version = attempts.get_version(attempt.problem_version_id)
    return Conversation(turns, attempt_service.hints_of(attempt, version), replies)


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
        state = status_of_turn(turn)
        if state != TurnStatus.WRITING and (turn.reply or turn.hint or turn.fresh_problem):
            return SavedTurn(
                turn.id,
                shown=_shown(turn, attempt_service.open_for(attempts, attempt)),
                reply=turn.reply,
                failed=state == TurnStatus.FAILED,
                assisted=attempt.assisted,
                replies=allowance_of(tutor, plans, student_id),
            )
    if status_of(attempt) == AttemptStatus.READ_ONLY:
        raise attempt_service.NotOpen
    writing = tutor.find_writing(conversation.id)
    if writing is not None:
        if status_of_turn(writing) == TurnStatus.WRITING:
            raise StillWriting
        writing.status = TurnStatus.FAILED
        tutor.flush()  # before the new one, because only one can be writing
    tutor.lock_replies(student_id)
    allowance = allowance_of(tutor, plans, student_id)
    if not allowance.left:
        raise NoRepliesLeft(allowance)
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
    concept = tutor.get_concept(opened.version, attempt.concept_code).content
    mistakes = {each["code"]: each["label"] for each in concept["misconceptions"]}
    unseen = []
    if offers_fresh_problem(attempt):
        unseen = _unseen(attempts, plans, opened, concept["prerequisites"])
    options = options_for(attempt, mistakes, unseen)
    new = NewTurn(
        id=turn.id,
        student_id=student_id,
        attempt_id=attempt_id,
        messages=_messages(past, text),
        instructions=decide_briefing(opened, concept, options, _before(tutor, attempts, attempt)),
        options=options,
    )
    tutor.commit()
    return new


def take_step(
    tutor: TutorRepository, attempts: AttemptRepository, turn: NewTurn, choice: Choice
) -> NextStep:
    """Carry out what the AI chose, unless the student has made it impossible meanwhile."""
    attempt = attempts.get(turn.attempt_id, lock=True)
    saved = tutor.get_turn(turn.id)
    if attempt is None or saved is None:
        raise attempt_service.AttemptNotFound  # deleted with the account
    if choice.action == "unlock_hint":
        if status_of(attempt) == AttemptStatus.OPEN and attempt.hints_unlocked < len(HINT_KINDS):
            attempt_service.unlock_next_hint(attempts, attempt)
            saved.hint = attempt.hints_unlocked
        else:
            choice = choice.model_copy(update={"action": "ask"})
    elif choice.action == "offer_fresh_problem":
        [offer] = [each for each in turn.options.fresh_problems if each.code == choice.problem]
        attempt_service.record_offer(attempts, attempt, offer.code)
        saved.fresh_problem = asdict(offer)
    saved.action, saved.mistake = choice.action, choice.mistake

    opened = attempt_service.open_for(attempts, attempt)
    own_words = [attempt.working, *(each.text for each in turn.messages if each.role == "user")]
    if choice.unlisted_mistake:
        _keep_unlisted(tutor, opened, choice.unlisted_mistake, own_words)
    concept = tutor.get_concept(opened.version, attempt.concept_code).content
    unlocked = is_solution_unlocked(attempt)
    step = NextStep(
        shown=_shown(saved, opened),
        instructions=write_briefing(opened, concept, choice, solution_unlocked=unlocked),
        check=None if unlocked else AnswerCheck(opened, own_words),
        hints_left=attempt.hints_unlocked < len(HINT_KINDS),
    )
    tutor.commit()
    return step


def record_help(attempts: AttemptRepository, attempt_id: uuid.UUID) -> None:
    """Before the first sentence is sent, so that help can't be missed."""
    attempt_service.record_tutor_reply(attempts, attempt_id)
    attempts.commit()


def finish_turn(
    tutor: TutorRepository,
    attempts: AttemptRepository,
    plans: PlanRepository,
    turn: NewTurn,
    reply: str,
    *,
    failed: bool,
) -> Finished:
    """Save the reply."""
    tutor.finish(turn.id, TurnStatus.FAILED if failed else TurnStatus.DONE, reply)
    attempt = attempts.get(turn.attempt_id)
    finished = Finished(
        assisted=attempt is not None and attempt.assisted,
        replies=allowance_of(tutor, plans, turn.student_id),
    )
    tutor.commit()
    return finished


def status_of_turn(turn: TutorTurn) -> TurnStatus:
    if turn.status == TurnStatus.WRITING and turn.created_at <= given_up_before():
        return TurnStatus.FAILED
    return TurnStatus(turn.status)


def _messages(past: Sequence[TutorTurn], text: str) -> list[Message]:
    messages = []
    for turn in past:
        messages += [Message("user", turn.text), Message("assistant", turn.reply)]
    return [*messages, Message("user", text)]


def _shown(turn: TutorTurn, opened: OpenedAttempt) -> Shown | None:
    if turn.hint:
        return HintShown(attempt_service.hints_of(opened.attempt, opened.version)[turn.hint - 1])
    if turn.fresh_problem:
        return FreshProblemOffered(Offer(**turn.fresh_problem))
    return None


def _unseen(
    attempts: AttemptRepository,
    plans: PlanRepository,
    opened: OpenedAttempt,
    prerequisites: list[str],
) -> list[Offer]:
    """A short list for the AI, with room for the Concepts that come first."""
    student_id = opened.attempt.account_id
    only_free = premium_until(plans, student_id) is None
    difficulty = opened.version.difficulty

    def find(concepts: list[str], limit: int) -> list[Offer]:
        found = attempts.list_unseen(
            student_id, concepts, difficulty=difficulty, only_free=only_free, limit=limit
        )
        return [
            Offer(
                code=version.content["id"],
                concept=concept,
                type=version.content["type"],
                difficulty=version.difficulty,
                estimated_minutes=version.content["estimated_minutes"],
            )
            for version, concept in found
        ]

    earlier = find(prerequisites, EARLIER_LISTED) if prerequisites else []
    return [*find([opened.attempt.concept_code], PROBLEMS_LISTED - len(earlier)), *earlier]


def _before(tutor: TutorRepository, attempts: AttemptRepository, attempt: Attempt) -> Before | None:
    earlier = tutor.find_before(attempt)
    if earlier is None:
        return None
    version = attempts.get_version(earlier.problem_version_id)
    concept = tutor.get_concept(version, earlier.concept_code).content
    names = {each["code"]: each["label"] for each in concept["misconceptions"]}
    codes = tutor.list_mistakes(earlier.id)
    return Before(
        concept=concept["name"],
        solve=solve_of(earlier),
        mistakes=[names[code] for code in codes if code in names],
    )


def _keep_unlisted(
    tutor: TutorRepository, opened: OpenedAttempt, description: str, own_words: list[str]
) -> None:
    """For the content team. Anything that could be personal is dropped."""
    name = tutor.get_name(opened.attempt.account_id)
    if is_impersonal(description, own_words, name):
        tutor.add(
            UnlistedMistake(
                problem_version_id=opened.version.id,
                concept_code=opened.attempt.concept_code,
                description=description,
                noticed_on=today_in_india(),
            )
        )
