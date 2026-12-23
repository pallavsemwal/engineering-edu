"""Free and Premium. The only place that decides whether a student can use a Concept."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from app.models.content import Concept
from app.models.plans import FreeConceptChange, PremiumAccess, PremiumChange
from app.repositories.plans import PlanRepository
from app.services.accounts import INDIA

MAX_CHANGES = 50


class AccountNotFound(Exception):
    pass


class ConceptNotFound(Exception):
    """Unknown, or not visible to students yet."""


class NeedsPremium(Exception):
    pass


@dataclass(frozen=True)
class FreeSetting:
    free: bool
    changes: list[FreeConceptChange]


def check_access(plans: PlanRepository, student_id: uuid.UUID, concept_code: str) -> None:
    """Raises unless this student can use this Concept right now."""
    found = plans.concept_and_premium(concept_code, student_id)
    if found is None or found[0].live_set_id is None:
        raise ConceptNotFound
    concept, premium_ends_at = found
    if not concept.is_free and not _is_running(premium_ends_at):
        raise NeedsPremium


def premium_until(plans: PlanRepository, account_id: uuid.UUID) -> datetime | None:
    """When Premium ends, or None on Free. It ends by itself, because every request checks."""
    premium = plans.get_premium(account_id)
    return premium.ends_at if premium is not None and _is_running(premium.ends_at) else None


def premium_changes(plans: PlanRepository, account_id: uuid.UUID) -> list[PremiumChange]:
    if plans.get_account(account_id) is None:
        raise AccountNotFound
    return plans.list_premium_changes(account_id, limit=MAX_CHANGES)


def grant_premium(
    plans: PlanRepository, account_id: uuid.UUID, ends_on: date, *, changed_by: uuid.UUID
) -> None:
    """Premium until the end of this day in India. Replaces any earlier end."""
    account = plans.get_account(account_id, lock=True)
    if account is None or account.deletion_requested_at is not None:
        raise AccountNotFound
    ends_at = datetime.combine(ends_on + timedelta(days=1), time.min, INDIA)
    premium = plans.get_premium(account_id)
    if premium is None or premium.ends_at != ends_at:
        premium = premium or PremiumAccess(account_id=account_id, ends_at=ends_at)
        premium.ends_at = ends_at
        plans.add(premium)
        plans.add(
            PremiumChange(
                account_id=account_id, change="granted", ends_on=ends_on, changed_by=changed_by
            )
        )
    plans.commit()


def end_premium(plans: PlanRepository, account_id: uuid.UUID, *, changed_by: uuid.UUID) -> None:
    if plans.get_account(account_id, lock=True) is None:
        raise AccountNotFound
    premium = plans.get_premium(account_id)
    if premium is not None and _is_running(premium.ends_at):
        plans.delete(premium)
        plans.add(
            PremiumChange(
                account_id=account_id, change="ended", ends_on=None, changed_by=changed_by
            )
        )
    plans.commit()


def free_setting(plans: PlanRepository, concept_code: str) -> FreeSetting:
    concept = _concept(plans, concept_code)
    return FreeSetting(concept.is_free, plans.list_free_changes(concept_code, limit=MAX_CHANGES))


def set_free(
    plans: PlanRepository, concept_code: str, free: bool, *, changed_by: uuid.UUID
) -> None:
    concept = _concept(plans, concept_code, lock=True)
    if concept.is_free != free:
        concept.is_free = free
        plans.add(FreeConceptChange(concept_code=concept_code, free=free, changed_by=changed_by))
    plans.commit()


def _concept(plans: PlanRepository, code: str, *, lock: bool = False) -> Concept:
    concept = plans.get_concept(code, lock=lock)
    if concept is None:
        raise ConceptNotFound
    return concept


def _is_running(ends_at: datetime | None) -> bool:
    return ends_at is not None and ends_at > datetime.now(UTC)
