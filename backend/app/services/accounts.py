import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.models.accounts import Account, SignInSession
from app.repositories.accounts import AccountRepository
from app.services.google import verify_google_token

INDIA = ZoneInfo("Asia/Kolkata")
ADULT_AGE = 18

NextStep = Literal["give_date_of_birth", "get_guardian_consent"]


class DateOfBirthAlreadySet(Exception):
    """It can't be changed, or a student under 18 could claim to be an adult."""


@dataclass(frozen=True)
class NewSession:
    token: str
    expires_at: datetime


def today_in_india() -> date:
    return datetime.now(INDIA).date()


def sign_in_with_google(accounts: AccountRepository, google_token: str) -> NewSession:
    person = verify_google_token(google_token)
    now = datetime.now(UTC)
    account_id = accounts.save_google_account(
        google_id=person.google_id, email=person.email, name=person.name
    )
    accounts.delete_expired_sessions(account_id, now=now)
    session = NewSession(
        token=secrets.token_urlsafe(32), expires_at=now + timedelta(days=settings.session_days)
    )
    accounts.add_session(
        SignInSession(
            token_hash=_hash(session.token), account_id=account_id, expires_at=session.expires_at
        )
    )
    accounts.commit()
    return session


def find_signed_in_account(accounts: AccountRepository, token: str) -> Account | None:
    return accounts.get_by_session(_hash(token), now=datetime.now(UTC))


def sign_out(accounts: AccountRepository, token: str) -> None:
    accounts.delete_session(_hash(token))
    accounts.commit()


def set_date_of_birth(
    accounts: AccountRepository, account_id: uuid.UUID, date_of_birth: date
) -> None:
    if not accounts.set_date_of_birth_once(account_id, date_of_birth):
        raise DateOfBirthAlreadySet
    accounts.commit()


def next_step(account: Account) -> NextStep | None:
    """What the student must do before using personal features. None means nothing is left."""
    if account.date_of_birth is None:
        return "give_date_of_birth"
    if not _is_adult(account.date_of_birth, on=today_in_india()):
        return "get_guardian_consent"
    return None


def _is_adult(date_of_birth: date, *, on: date) -> bool:
    had_birthday = (on.month, on.day) >= (date_of_birth.month, date_of_birth.day)
    age = on.year - date_of_birth.year - (0 if had_birthday else 1)
    return age >= ADULT_AGE


def _hash(token: str) -> bytes:
    # Plain SHA-256 is enough: the token is long and random, so it can't be guessed.
    return hashlib.sha256(token.encode()).digest()
