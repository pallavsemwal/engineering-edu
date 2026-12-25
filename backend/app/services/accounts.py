import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.tokens import hash_token, new_token
from app.models.accounts import Account, SignInSession
from app.repositories.accounts import AccountRepository
from app.services.google import verify_google_token

INDIA = ZoneInfo("Asia/Kolkata")
ADULT_AGE = 18


class DateOfBirthAlreadySet(Exception):
    """It can't be changed, or a student under 18 could claim to be an adult."""


class AccountBeingDeleted(Exception):
    pass


@dataclass(frozen=True)
class NewSession:
    token: str
    expires_at: datetime


def today_in_india() -> date:
    return datetime.now(INDIA).date()


def sign_in_with_google(accounts: AccountRepository, google_token: str) -> NewSession:
    person = verify_google_token(google_token)
    account_id = accounts.save_google_account(
        google_id=person.google_id, email=person.email, name=person.name
    )
    if account_id is None:
        raise AccountBeingDeleted
    return start_session(accounts, account_id)


def start_session(accounts: AccountRepository, account_id: uuid.UUID) -> NewSession:
    now = datetime.now(UTC)
    accounts.delete_expired_sessions(account_id, now=now)
    session = NewSession(token=new_token(), expires_at=now + timedelta(days=settings.session_days))
    accounts.add_session(
        SignInSession(
            token_hash=hash_token(session.token),
            account_id=account_id,
            expires_at=session.expires_at,
        )
    )
    accounts.commit()
    return session


def find_signed_in_account(accounts: AccountRepository, token: str) -> Account | None:
    return accounts.get_by_session(hash_token(token), now=datetime.now(UTC))


def sign_out(accounts: AccountRepository, token: str) -> None:
    accounts.delete_session(hash_token(token))
    accounts.commit()


def set_date_of_birth(
    accounts: AccountRepository, account_id: uuid.UUID, date_of_birth: date
) -> None:
    if not accounts.set_date_of_birth_once(account_id, date_of_birth):
        raise DateOfBirthAlreadySet
    accounts.commit()


def latest_adult_birthday() -> date:
    """Anyone born on or before this day is 18 or over today, in India."""
    today = today_in_india()
    try:
        return today.replace(year=today.year - ADULT_AGE)
    except ValueError:  # today is 29 February, and that year had none
        return date(today.year - ADULT_AGE, 2, 28)


def is_adult(account: Account) -> bool:
    """False until they give their date of birth."""
    return account.date_of_birth is not None and account.date_of_birth <= latest_adult_birthday()
