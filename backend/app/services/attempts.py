"""A student's work on one Problem, from opening it to solving or leaving it."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.config import settings
from app.models.attempts import Attempt, AttemptAnswer, AttemptStatus, Result, SessionEvent
from app.models.content import ProblemVersion
from app.repositories.attempts import AttemptRepository
from app.repositories.plans import PlanRepository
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


class RequestReused(Exception):
    """The same request ID came with a different answer."""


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
        )
        attempts.add(attempt)
        _record(attempts, attempt, "attempt_started")
    attempts.commit()
    return _opened(attempts, attempt)


def read_attempt(
    attempts: AttemptRepository, plans: PlanRepository, student_id: uuid.UUID, attempt_id: uuid.UUID
) -> OpenedAttempt:
    return _opened(attempts, _own(attempts, plans, student_id, attempt_id))


def list_attempts(
    attempts: AttemptRepository,
    student_id: uuid.UUID,
    *,
    only_open: bool,
    after: uuid.UUID | None,
    limit: int,
) -> list[Attempt]:
    return attempts.list_newest(
        student_id, open_since=_open_since() if only_open else None, after=after, limit=limit
    )


def save_working(
    attempts: AttemptRepository,
    plans: PlanRepository,
    student_id: uuid.UUID,
    attempt_id: uuid.UUID,
    text: str,
) -> None:
    attempt = _own(attempts, plans, student_id, attempt_id, lock=True)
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
    attempt = _own(attempts, plans, student_id, attempt_id, lock=True)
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
    if given.result == Result.CORRECT:
        attempt.status = AttemptStatus.SOLVED
    _record(attempts, attempt, "answered", answer_id=str(given.id), result=given.result)
    attempts.commit()
    return given, attempt.status


def status_of(attempt: Attempt) -> AttemptStatus:
    if attempt.status == AttemptStatus.OPEN and attempt.last_active_at <= _open_since():
        return AttemptStatus.READ_ONLY
    return AttemptStatus(attempt.status)


def _open_since() -> datetime:
    return datetime.now(UTC) - timedelta(days=settings.attempt_open_days)


def _own(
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


def _check_open(attempt: Attempt) -> None:
    if status_of(attempt) != AttemptStatus.OPEN:
        raise NotOpen


def _opened(attempts: AttemptRepository, attempt: Attempt) -> OpenedAttempt:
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


def _record(attempts: AttemptRepository, attempt: Attempt, kind: str, **details: str) -> None:
    """Every action counts as work, so it also keeps the Attempt open."""
    attempt.last_active_at = datetime.now(UTC)
    attempts.add(
        SessionEvent(
            account_id=attempt.account_id, attempt_id=attempt.id, type=kind, details=details
        )
    )
