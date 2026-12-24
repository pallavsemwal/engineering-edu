"""Deleting accounts. Access stops at once, and an hourly job deletes the data some days later.

Adding a table? List it in DELETED or KEPT. A test fails until you do, and another checks that
nothing personal is left behind.
"""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import Engine
from sqlmodel import Session

from app.core.config import settings
from app.repositories.accounts import AccountRepository
from app.repositories.consent import ConsentRepository
from app.repositories.staff import StaffRepository
from app.services.accounts import latest_adult_birthday
from app.services.staff import remove_own_roles

# Rows that go with the account. Each table needs a foreign key to accounts with ON DELETE CASCADE.
DELETED = {
    "accounts",
    "sign_in_sessions",
    "consent_requests",
    "guardian_links",
    "staff_roles",
    "premium_access",
    "attempts",
    "attempt_answers",
    "session_events",
    "tutor_conversations",
    "tutor_turns",
}

# Rows that stay, and why that is all right. None may hold a name, address or anything a person
# wrote. Account IDs are random, and point to nobody once the account is gone.
KEPT = {
    "consent_events": "Proof of what was agreed and when. Account IDs only.",
    "staff_role_changes": "The record of who could do what. Account IDs only.",
    "premium_changes": "Who was given Premium and until when. Account IDs only.",
    "free_concept_changes": "Which Concepts were free. The approver's account ID only.",
    "llm_requests": "Costs only. Never says who a request was for.",
    "subjects": "Content, not about people.",
    "units": "Content, not about people.",
    "chapters": "Content, not about people.",
    "concepts": "Content, not about people.",
    "content_sets": "Content, not about people.",
    "problems": "Content, not about people.",
    "concept_versions": "Content. Its author's account ID only.",
    "problem_versions": "Content. Its author's account ID only.",
    "content_reviews": "Who approved what, by account ID only. Notes are about the content.",
    "live_set_changes": "Who switched the live set, by account ID only.",
    "unlisted_mistakes": "For the content team. Never says whose, and personal ones are refused.",
    "content_imports": "Who uploaded, by account ID only. The files are cleared when finished.",
}

BATCH = 100

logger = structlog.get_logger(__name__)


class HasCurrentStudents(Exception):
    """Nobody else could withdraw consent for these students."""


class DeletionFailed(Exception):
    pass


def request_deletion(
    accounts: AccountRepository,
    consent: ConsentRepository,
    staff: StaffRepository,
    account_id: uuid.UUID,
) -> None:
    """Stop all access now. The data is deleted later, and this can't be undone."""
    account = consent.lock_account(account_id)
    if account is None:
        return
    if consent.has_current_students(account_id, born_after=latest_adult_birthday()):
        raise HasCurrentStudents
    remove_own_roles(staff, account_id)
    now = datetime.now(UTC)
    consent.close_requests(account_id, now=now)
    accounts.delete_all_sessions(account_id)
    # Keep the earlier time if consent was already withdrawn.
    account.deletion_requested_at = account.deletion_requested_at or now
    accounts.commit()


def delete_due_accounts(engine: Engine) -> None:
    """Delete every account whose wait is over. Safe to run again, or twice at once."""
    requested_by = datetime.now(UTC) - timedelta(days=settings.deletion_wait_days)
    last: uuid.UUID | None = None
    deleted = failed = 0
    while True:
        with Session(engine) as session:
            due = AccountRepository(session).list_due_for_deletion(
                requested_by=requested_by, after=last, limit=BATCH
            )
        if not due:
            break
        for account_id in due:
            try:
                _delete_everything(engine, account_id)
                deleted += 1
            except Exception:  # one bad account must not keep the others' data here
                logger.exception("account could not be deleted", account_id=str(account_id))
                failed += 1
        last = due[-1]
    logger.info("accounts deleted", deleted=deleted, failed=failed)
    if failed:
        raise DeletionFailed(f"{failed} accounts could not be deleted")


def _delete_everything(engine: Engine, account_id: uuid.UUID) -> None:
    """Delete data kept outside Postgres, such as photos, here first, before the account."""
    with Session(engine) as session:
        accounts = AccountRepository(session)
        accounts.delete_account(account_id)
        accounts.commit()
