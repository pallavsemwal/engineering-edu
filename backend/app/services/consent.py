"""Consent is a logbook: the newest entry for a student decides whether they can use the app."""

import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import Engine
from sqlmodel import Session

from app.core.config import settings
from app.core.email import send_email
from app.core.tokens import hash_token, new_token
from app.models.accounts import Account
from app.models.consent import ConsentAction, ConsentEvent, ConsentRequest
from app.repositories.consent import ConsentRepository
from app.services import consent_notice
from app.services.accounts import is_adult, latest_adult_birthday
from app.services.guardian_check import may_approve

NextStep = Literal[
    "give_date_of_birth", "get_guardian_consent", "give_consent", "consent_withdrawn"
]
Status = Literal["not_given", "waiting", "active", "withdrawn", "account_deleted"]


class NotAllowed(Exception):
    """This person can't do this now. The message is safe to show."""


class NoticeChanged(Exception):
    """They agreed to wording that is no longer current."""


class TooManyRequests(Exception):
    pass


class LinkNotValid(Exception):
    """Unknown, used, replaced or expired. Never say which."""


class GuardianNotAccepted(Exception):
    pass


class StudentNotFound(Exception):
    pass


@dataclass(frozen=True)
class LinkedStudent:
    id: uuid.UUID
    name: str
    consent: Status


def next_step(consent: ConsentRepository, account: Account) -> NextStep | None:
    """What the student must do before using personal features. None means nothing is left."""
    if account.date_of_birth is None:
        return "give_date_of_birth"
    current = _status(consent.latest_event(account.id), account)
    if current == "active":
        return None
    if current == "withdrawn":
        return "consent_withdrawn"
    return "give_consent" if is_adult(account) else "get_guardian_consent"


def status(consent: ConsentRepository, account: Account) -> Status:
    current = _status(consent.latest_event(account.id), account)
    if (
        current == "not_given"
        and not is_adult(account)
        and consent.has_open_request(account.id, now=datetime.now(UTC))
    ):
        return "waiting"
    return current


def agree_for_self(consent: ConsentRepository, account: Account, *, notice_version: str) -> None:
    _check_notice(notice_version)
    student = _lock(consent, account.id)
    if not is_adult(student):
        raise NotAllowed("Only students who are 18 or over can agree for themselves.")
    if _status(consent.latest_event(student.id), student) != "active":
        _record(consent, student.id, student.id, ConsentAction.APPROVED)
    consent.commit()


def ask_guardian(
    consent: ConsentRepository,
    account: Account,
    guardian_email: str,
    *,
    may_email: Callable[[str], bool],
) -> uuid.UUID:
    """Replace any earlier request with a new one. Returns its ID, for the email job."""
    now = datetime.now(UTC)
    student = _lock(consent, account.id)
    if student.date_of_birth is None or is_adult(student):
        raise NotAllowed("Only students under 18 need a Guardian.")
    if consent.latest_event(student.id) is not None:
        raise NotAllowed("A Guardian has already decided for this account.")
    if guardian_email == student.email.lower():
        raise NotAllowed("Enter your Guardian's email address, not your own.")
    since = now - timedelta(days=1)
    if consent.count_requests_since(student.id, since) >= settings.consent_requests_per_day:
        raise TooManyRequests
    if not may_email(guardian_email):
        raise TooManyRequests
    consent.close_requests(student.id, now=now)
    request = ConsentRequest(
        student_id=student.id,
        guardian_email=guardian_email,
        created_at=now,
        expires_at=now + timedelta(days=settings.consent_link_days),
    )
    request_id = request.id
    consent.add_request(request)
    consent.commit()
    return request_id


def send_request_email(engine: Engine, request_id: uuid.UUID) -> None:
    """Email the Guardian. Safe to run again: it makes a new link, or does nothing once sent."""
    with Session(engine) as session:
        consent = ConsentRepository(session)
        request = consent.get_request(request_id, lock=True)
        if request is None or request.sent_at is not None or not _works(request):
            return
        student = consent.get_account(request.student_id)
        address = request.guardian_email
        if student is None or address is None:
            return
        token = new_token()
        request.token_hash = hash_token(token)
        text = _email_text(_plain_name(student.name), token)
        consent.commit()  # before sending, so the link works as soon as it arrives

        send_email(address, "A student asks for your approval on ProveIt", text)

        request.sent_at = datetime.now(UTC)
        consent.commit()


def open_request(consent: ConsentRepository, token: str) -> str:
    """The name of the student who is asking. Doesn't use up the link."""
    request = consent.find_request(hash_token(token))
    student = consent.get_account(request.student_id) if request and _works(request) else None
    if student is None or is_adult(student):
        raise LinkNotValid
    return student.name


def approve(
    consent: ConsentRepository, guardian: Account, token: str, *, notice_version: str
) -> None:
    _check_notice(notice_version)
    found = consent.find_request(hash_token(token))
    if found is None:
        raise LinkNotValid
    student = consent.lock_account(found.student_id)
    # Read it again now that we hold the lock: someone else may have just used it.
    request = consent.get_request(found.id)
    if student is None or request is None or not _works(request) or is_adult(student):
        raise LinkNotValid
    if not may_approve(guardian, student):
        raise GuardianNotAccepted
    # They may be deleting their account at this moment.
    approver = consent.lock_account(guardian.id)
    if approver is None or approver.deletion_requested_at is not None:
        raise GuardianNotAccepted
    consent.close_requests(student.id, now=datetime.now(UTC))
    consent.link_guardian(student_id=student.id, guardian_id=guardian.id)
    _record(consent, student.id, guardian.id, ConsentAction.APPROVED)
    consent.commit()


def list_students(
    consent: ConsentRepository, guardian: Account, *, after: uuid.UUID | None, limit: int
) -> list[LinkedStudent]:
    """The Guardian's students. Someone who turns 18 is no longer included."""
    students = consent.list_students(
        guardian.id, born_after=latest_adult_birthday(), after=after, limit=limit
    )
    events = consent.latest_events(student.id for student in students)
    return [
        LinkedStudent(student.id, student.name, _status(events.get(student.id), student))
        for student in students
    ]


def withdraw(consent: ConsentRepository, guardian: Account, student_id: uuid.UUID) -> None:
    """Stop the student's access. This is final: a job deletes their account within 7 days."""
    student = consent.lock_account(student_id)
    if student is None or is_adult(student) or not consent.is_guardian_of(guardian.id, student.id):
        raise StudentNotFound
    if _status(consent.latest_event(student.id), student) == "active":
        _record(consent, student.id, guardian.id, ConsentAction.WITHDRAWN)
        student.deletion_requested_at = datetime.now(UTC)
    consent.commit()


def forget_expired_addresses(engine: Engine) -> None:
    with Session(engine) as session:
        consent = ConsentRepository(session)
        consent.forget_expired_addresses(now=datetime.now(UTC))
        consent.commit()


def _status(event: ConsentEvent | None, student: Account) -> Status:
    if event is not None and event.action == ConsentAction.WITHDRAWN:
        return "withdrawn"
    if student.deletion_requested_at is not None:
        return "account_deleted"
    if event is None:
        return "not_given"
    # Adults must agree for themselves, and nobody under 18 can.
    agreed_for_self = event.actor_id == student.id
    return "active" if agreed_for_self == is_adult(student) else "not_given"


def _works(request: ConsentRequest) -> bool:
    return request.closed_at is None and request.expires_at > datetime.now(UTC)


def _lock(consent: ConsentRepository, student_id: uuid.UUID) -> Account:
    student = consent.lock_account(student_id)
    if student is None or student.deletion_requested_at is not None:
        raise NotAllowed("This account is deleted or being deleted.")
    return student


def _check_notice(version: str) -> None:
    if version != consent_notice.VERSION:
        raise NoticeChanged


def _record(
    consent: ConsentRepository, student_id: uuid.UUID, actor_id: uuid.UUID, action: ConsentAction
) -> None:
    consent.add_event(
        ConsentEvent(
            student_id=student_id,
            actor_id=actor_id,
            action=action,
            notice_version=consent_notice.VERSION,
        )
    )


def _plain_name(name: str) -> str:
    """Letters only, so nobody can put a link in their name and have us email it."""
    letters = "".join(
        char if char in "'-" or unicodedata.category(char)[0] in "LM" else " " for char in name
    )
    return " ".join(letters.split())[:60] or "A student"


def _email_text(student_name: str, token: str) -> str:
    # After a #, the token never reaches a server's logs. DRAFT wording, owned by legal.
    return f"""Hello,

{student_name} wants to use ProveIt to prepare for JEE and gave us your address as their Guardian.
Because they are under 18, they can start only if you approve.

See what you would be agreeing to, and approve here:
{settings.web_app_url.rstrip("/")}/consent#{token}

If you don't know this student, ignore this email and nothing will happen.

ProveIt
"""
