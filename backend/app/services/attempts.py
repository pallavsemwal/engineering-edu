"""A student's work on one Problem, from opening it to solving or leaving it."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.models.attempts import Attempt, AttemptAnswer, AttemptStatus, Result, SessionEvent
from app.models.content import ProblemVersion
from app.repositories.attempts import AttemptRepository
from app.repositories.plans import PlanRepository
from app.services.attempt_rules import (
    HINT_KINDS,
    HintKind,
    is_solution_unlocked,
    offers_fresh_problem,
    open_since,
    restarts_tries,
    status_of,
)
from app.services.content.images import LinkedImage, linked
from app.services.content.marking import mark_number, mark_options
from app.services.plans import check_access

MAX_ANSWERS_SHOWN = 100


class ProblemNotFound(Exception):
    """Unknown, or not visible to students."""


class AttemptNotFound(Exception):
    """Unknown, or another student's."""


class NotOpen(Exception):
    """It is solved, or was left for too long."""


class DoesNotFit(Exception):
    """This kind of answer doesn't belong to this kind of Problem."""


class OutOfOrder(Exception):
    """An earlier Hint is still locked."""


class SolutionLocked(Exception):
    """It needs every Hint and another try."""


class RequestReused(Exception):
    """The same request ID came with a different answer."""


class NotFinished(Exception):
    """A Fresh Problem comes after this one is solved, or its solution was opened."""


@dataclass(frozen=True)
class Hint:
    number: int
    kind: HintKind
    text: str
    image: LinkedImage | None


@dataclass(frozen=True)
class Step:
    text: str
    latex: str
    image: LinkedImage | None


@dataclass(frozen=True)
class OpenedAttempt:
    attempt: Attempt
    version: ProblemVersion
    answers: list[AttemptAnswer]


def open_problem(
    attempts: AttemptRepository, plans: PlanRepository, student_id: uuid.UUID, code: str
) -> OpenedAttempt:
    """Carry on with the open Attempt, or start one."""
    attempts.lock_account(student_id)
    attempt = attempts.find_open(student_id, code)
    if attempt is not None and status_of(attempt) == AttemptStatus.READ_ONLY:
        attempt.status = AttemptStatus.READ_ONLY
        attempts.flush()  # before the new one, because only one can be open
        attempt = None
    if attempt is not None:
        check_access(plans, student_id, attempt.concept_code)
        _record(attempts, attempt, "attempt_resumed")
    else:
        found = attempts.live_problem(code)
        if found is None:
            raise ProblemNotFound
        version, concept_code = found
        check_access(plans, student_id, concept_code)
        attempt = Attempt(
            account_id=student_id,
            problem_version_id=version.id,
            problem_code=code,
            concept_code=concept_code,
            fresh=not attempts.has_opened(student_id, code),
        )
        attempts.add(attempt)
        _record(attempts, attempt, "attempt_started")
    attempts.commit()
    return open_for(attempts, attempt)


def read_attempt(
    attempts: AttemptRepository, plans: PlanRepository, student_id: uuid.UUID, attempt_id: uuid.UUID
) -> OpenedAttempt:
    return open_for(attempts, find_own(attempts, plans, student_id, attempt_id))


def list_attempts(
    attempts: AttemptRepository,
    student_id: uuid.UUID,
    *,
    only_open: bool,
    after: uuid.UUID | None,
    limit: int,
) -> list[Attempt]:
    return attempts.list_newest(
        student_id, open_since=open_since() if only_open else None, after=after, limit=limit
    )


def save_working(
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    text: str,
) -> None:
    attempt = find_own(attempts, plans, student_id, attempt_id, lock=True)
    _check_open(attempt)
    attempt.working = text
    _record(attempts, attempt, "working_saved")
    attempts.commit()


def answer(
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    *,
    request_id: uuid.UUID,
    number: Decimal | None,
    options: list[str] | None,
) -> tuple[AttemptAnswer, AttemptStatus]:
    """Mark an answer. Sending the same request again gives the same result."""
    attempt = find_own(attempts, plans, student_id, attempt_id, lock=True)
    written = None if number is None else str(number)
    chosen = None if options is None else sorted(options)
    earlier = attempts.find_answer(attempt.id, request_id)
    if earlier is not None:
        if (earlier.number, earlier.options) != (written, chosen):
            raise RequestReused
        return earlier, status_of(attempt)
    _check_open(attempt)
    content = attempts.get_version(attempt.problem_version_id).content
    given = AttemptAnswer(
        account_id=student_id,
        attempt_id=attempt.id,
        request_id=request_id,
        number=written,
        options=chosen,
        result=_mark(content, number, chosen),
    )
    attempts.add(given)
    attempt.tries_since_hint += 1
    if given.result == Result.CORRECT:
        attempt.status = AttemptStatus.SOLVED
    _record(attempts, attempt, "answered", answer_id=str(given.id), result=given.result)
    attempts.commit()
    return given, attempt.status


def unlock_hint(
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    number: int,
) -> Hint:
    """Unlock the next Hint. Asking for one that is already unlocked shows it again."""
    attempt = find_own(attempts, plans, student_id, attempt_id, lock=True)
    if number > attempt.hints_unlocked:
        _check_open(attempt)
        if number != attempt.hints_unlocked + 1:
            raise OutOfOrder
        unlock_next_hint(attempts, attempt)
        attempts.commit()
    version = attempts.get_version(attempt.problem_version_id)
    return hints_of(attempt, version)[number - 1]


def unlock_next_hint(attempts: AttemptRepository, attempt: Attempt) -> None:
    """The Attempt must be open, locked and have a Hint left. The caller commits."""
    attempt.hints_unlocked += 1
    if restarts_tries(attempt.hints_unlocked):
        attempt.tries_since_hint = 0
    attempt.assisted = True
    _record(attempts, attempt, "hint_unlocked", number=attempt.hints_unlocked)


def record_offer(attempts: AttemptRepository, attempt: Attempt, problem_code: str) -> None:
    """The caller commits."""
    _record(attempts, attempt, "fresh_problem_offered", problem=problem_code)


def open_solution(
    attempts: AttemptRepository, plans: PlanRepository, student_id: uuid.UUID, attempt_id: uuid.UUID
) -> list[Step]:
    """The approved steps. Opening them before solving counts as help."""
    attempt = find_own(attempts, plans, student_id, attempt_id, lock=True)
    if not is_solution_unlocked(attempt):
        _check_open(attempt)
        raise SolutionLocked
    if not attempt.solution_opened:
        attempt.solution_opened = True
        if attempt.status != AttemptStatus.SOLVED:
            attempt.assisted = True
        _record(attempts, attempt, "solution_opened")
        attempts.commit()
    version = attempts.get_version(attempt.problem_version_id)
    return [
        Step(step["text"], step["latex"], linked(step["image"], version.images))
        for step in version.content["solution_steps"]
    ]


def find_fresh_problem(
    attempts: AttemptRepository, plans: PlanRepository, student_id: uuid.UUID, attempt_id: uuid.UUID
) -> ProblemVersion | None:
    """A Problem on the same Concept that they never opened, or None if none is left."""
    attempt = find_own(attempts, plans, student_id, attempt_id)
    if not offers_fresh_problem(attempt):
        raise NotFinished
    difficulty = attempts.get_version(attempt.problem_version_id).difficulty
    found = attempts.list_unseen(
        student_id, [attempt.concept_code], difficulty=difficulty, only_free=False, limit=1
    )
    return found[0][0] if found else None


def hints_of(attempt: Attempt, version: ProblemVersion) -> list[Hint]:
    """Only the unlocked ones."""
    shown = []
    for number, kind in enumerate(HINT_KINDS[: attempt.hints_unlocked], start=1):
        hint = version.content["hints"][kind]
        if isinstance(hint, str):  # a Hint with no image is plain text
            hint = {"text": hint, "image": None}
        shown.append(Hint(number, kind, hint["text"], linked(hint["image"], version.images)))
    return shown


def find_own(
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    *,
    lock: bool = False,
) -> Attempt:
    attempt = attempts.get(attempt_id, lock=lock)
    if attempt is None or attempt.account_id != student_id:
        raise AttemptNotFound
    check_access(plans, student_id, attempt.concept_code)
    return attempt


def record_tutor_reply(attempts: AttemptRepository, attempt_id: uuid.UUID) -> None:
    """Any reply is help, but help after solving changes nothing."""
    attempt = attempts.get(attempt_id, lock=True)
    if attempt is None:  # deleted with the account
        return
    if attempt.status != AttemptStatus.SOLVED:
        attempt.assisted = True
    _record(attempts, attempt, "tutor_replied")


def _check_open(attempt: Attempt) -> None:
    if status_of(attempt) != AttemptStatus.OPEN:
        raise NotOpen


def open_for(attempts: AttemptRepository, attempt: Attempt) -> OpenedAttempt:
    return OpenedAttempt(
        attempt,
        attempts.get_version(attempt.problem_version_id),
        attempts.list_answers(attempt.id, limit=MAX_ANSWERS_SHOWN),
    )


def _mark(content: dict[str, Any], number: Decimal | None, options: list[str] | None) -> Result:
    key = content["answer"]
    if content["type"] == "numeric":
        if number is None:
            raise DoesNotFit
        return mark_number(number, key["value"], key["tolerance"])
    if options is None or (content["type"] == "mcq_single" and len(options) != 1):
        raise DoesNotFit
    return mark_options(options, key["keys"])


def _record(attempts: AttemptRepository, attempt: Attempt, kind: str, **details: str | int) -> None:
    """Every action counts as work, so it also keeps the Attempt open."""
    attempt.last_active_at = datetime.now(UTC)
    attempts.add(
        SessionEvent(
            account_id=attempt.account_id, attempt_id=attempt.id, type=kind, details=details
        )
    )
