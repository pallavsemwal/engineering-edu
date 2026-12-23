"""The product's rules about help and solving, together here so that they are easy to change.

How many Hints and tries the solution needs, and how long an Attempt stays open, are settings.
Which Problem is offered as a Fresh Problem is decided by `AttemptRepository.find_unseen`.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal, get_args

from app.core.config import settings
from app.models.attempts import Attempt, AttemptStatus

HintKind = Literal["nudge", "principle", "guided_step", "walkthrough"]
HINT_KINDS: tuple[HintKind, ...] = get_args(HintKind)  # in the order they unlock
Solve = Literal["independent", "assisted"]


def open_since() -> datetime:
    """An Attempt with no work since then is read-only."""
    return datetime.now(UTC) - timedelta(days=settings.attempt_open_days)


def status_of(attempt: Attempt) -> AttemptStatus:
    if attempt.status == AttemptStatus.OPEN and attempt.last_active_at <= open_since():
        return AttemptStatus.READ_ONLY
    return AttemptStatus(attempt.status)


def solve_of(attempt: Attempt) -> Solve | None:
    """Any help before solving makes it assisted. Help afterwards changes nothing."""
    if attempt.status != AttemptStatus.SOLVED:
        return None
    return "assisted" if attempt.assisted else "independent"


def restarts_tries(hint_number: int) -> bool:
    """The tries that open the solution must come after the last Hint it needs."""
    return hint_number <= settings.solution_needs_hints


def is_solution_unlocked(attempt: Attempt) -> bool:
    """Solving the Problem opens it too, because there is nothing left to give away."""
    if attempt.solution_opened or attempt.status == AttemptStatus.SOLVED:
        return True
    return (
        status_of(attempt) == AttemptStatus.OPEN
        and attempt.hints_unlocked >= settings.solution_needs_hints
        and attempt.tries_since_hint >= settings.solution_needs_tries
    )


def offers_fresh_problem(attempt: Attempt) -> bool:
    return attempt.status == AttemptStatus.SOLVED or attempt.solution_opened
