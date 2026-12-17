import uuid
from datetime import date, datetime

from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models.accounts import Account, SignInSession


class AccountRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save_google_account(self, *, google_id: str, email: str, name: str) -> uuid.UUID:
        """Create the account, or update its details. Safe when two sign-ins happen at once."""
        new = Account(google_id=google_id, email=email, name=name)
        statement = (
            insert(Account)
            .values(new.model_dump())
            .on_conflict_do_update(
                index_elements=[col(Account.google_id)], set_={"email": email, "name": name}
            )
            .returning(col(Account.id))
        )
        account_id: uuid.UUID = self._session.execute(statement).scalar_one()
        return account_id

    def set_date_of_birth_once(self, account_id: uuid.UUID, date_of_birth: date) -> bool:
        """Set the date of birth unless there already is one. Returns whether it was set."""
        statement = (
            update(Account)
            .where(col(Account.id) == account_id, col(Account.date_of_birth).is_(None))
            .values(date_of_birth=date_of_birth)
            .returning(col(Account.id))
        )
        return self._session.execute(statement).first() is not None

    def add_session(self, session: SignInSession) -> None:
        self._session.add(session)

    def get_by_session(self, token_hash: bytes, *, now: datetime) -> Account | None:
        return self._session.exec(
            select(Account)
            .join(SignInSession)
            .where(col(SignInSession.token_hash) == token_hash, col(SignInSession.expires_at) > now)
        ).first()

    def delete_session(self, token_hash: bytes) -> None:
        self._session.execute(
            delete(SignInSession).where(col(SignInSession.token_hash) == token_hash)
        )

    def delete_expired_sessions(self, account_id: uuid.UUID, *, now: datetime) -> None:
        self._session.execute(
            delete(SignInSession).where(
                col(SignInSession.account_id) == account_id, col(SignInSession.expires_at) <= now
            )
        )

    def commit(self) -> None:
        self._session.commit()
