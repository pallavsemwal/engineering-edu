"""How many replies a student has left today. Every reply counts, whichever Attempt it is about."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from app.core.config import settings
from app.repositories.plans import PlanRepository
from app.repositories.tutor import TutorRepository
from app.services.plans import premium_until

# A crash can't mark its turn as failed, so it counts as failed this long after its time limit.
CRASH_MARGIN_SECONDS = 15


@dataclass(frozen=True)
class Allowance:
    limit: int
    left: int
    resets_at: datetime
    notice: str | None


def allowance_of(tutor: TutorRepository, plans: PlanRepository, student_id: uuid.UUID) -> Allowance:
    """A reply being written counts. The rules are settings."""
    if premium_until(plans, student_id) is not None:
        limit, notice_after = settings.tutor_replies_premium, settings.tutor_notice_premium
    else:
        limit, notice_after = settings.tutor_replies_free, settings.tutor_notice_free
    zone = settings.tutor_reset_timezone
    today = datetime.now(zone).date()
    used = tutor.count_replies(
        student_id,
        since=datetime.combine(today, time.min, zone),
        writing_since=given_up_before(),
        partial=settings.tutor_count_partial_replies,
    )
    left = max(limit - used, 0)
    resets_at = datetime.combine(today + timedelta(days=1), time.min, zone).astimezone(UTC)
    notice = None
    if left and notice_after is not None and used >= notice_after:
        notice = f"Tutor replies left today: {left}."
    return Allowance(limit, left, resets_at, notice)


def given_up_before() -> datetime:
    """A reply that started before this and isn't finished was lost in a crash."""
    limit = timedelta(seconds=settings.tutor_reply_seconds + CRASH_MARGIN_SECONDS)
    return datetime.now(UTC) - limit
