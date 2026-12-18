import uuid
from collections.abc import Iterable
from datetime import date, datetime

from sqlalchemy import func, update
from sqlmodel import Session, col, select

from app.models.accounts import Account
from app.models.consent import ConsentEvent, ConsentRequest, GuardianLink


class ConsentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_account(self, account_id: uuid.UUID) -> Account | None:
        """Everything that changes a student's consent takes this lock first, one at a time.

        Deleting an account takes it too. If you need both, lock the student before the Guardian.
        """
        statement = (
            select(Account)
            .where(col(Account.id) == account_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self._session.exec(statement).first()

    # The logbook

    def add_event(self, event: ConsentEvent) -> None:
        self._session.add(event)

    def latest_event(self, student_id: uuid.UUID) -> ConsentEvent | None:
        statement = (
            select(ConsentEvent)
            .where(col(ConsentEvent.student_id) == student_id)
            .order_by(col(ConsentEvent.id).desc())
            .limit(1)
        )
        return self._session.exec(statement).first()

    def latest_events(self, student_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ConsentEvent]:
        statement = (
            select(ConsentEvent)
            .where(col(ConsentEvent.student_id).in_(list(student_ids)))
            .distinct(col(ConsentEvent.student_id))
            .order_by(col(ConsentEvent.student_id), col(ConsentEvent.id).desc())
        )
        return {event.student_id: event for event in self._session.exec(statement)}

    # Requests to a Guardian

    def add_request(self, request: ConsentRequest) -> None:
        self._session.add(request)

    def get_request(self, request_id: uuid.UUID, *, lock: bool = False) -> ConsentRequest | None:
        return self._session.get(
            ConsentRequest, request_id, with_for_update=lock or None, populate_existing=True
        )

    def find_request(self, token_hash: bytes) -> ConsentRequest | None:
        statement = select(ConsentRequest).where(col(ConsentRequest.token_hash) == token_hash)
        return self._session.exec(statement).first()

    def has_open_request(self, student_id: uuid.UUID, *, now: datetime) -> bool:
        statement = (
            select(ConsentRequest.id)
            .where(
                col(ConsentRequest.student_id) == student_id,
                col(ConsentRequest.closed_at).is_(None),
                col(ConsentRequest.expires_at) > now,
            )
            .limit(1)
        )
        return self._session.exec(statement).first() is not None

    def count_requests_since(self, student_id: uuid.UUID, since: datetime) -> int:
        statement = select(func.count()).where(
            col(ConsentRequest.student_id) == student_id, col(ConsentRequest.created_at) > since
        )
        return self._session.exec(statement).one()

    def close_requests(self, student_id: uuid.UUID, *, now: datetime) -> None:
        self._session.execute(
            update(ConsentRequest)
            .where(
                col(ConsentRequest.student_id) == student_id,
                col(ConsentRequest.closed_at).is_(None),
            )
            .values(closed_at=now, guardian_email=None)
        )

    def forget_expired_addresses(self, *, now: datetime) -> None:
        self._session.execute(
            update(ConsentRequest)
            .where(
                col(ConsentRequest.guardian_email).is_not(None),
                col(ConsentRequest.expires_at) <= now,
            )
            .values(guardian_email=None)
        )

    # Guardians

    def get_account(self, account_id: uuid.UUID) -> Account | None:
        return self._session.get(Account, account_id)

    def link_guardian(self, *, student_id: uuid.UUID, guardian_id: uuid.UUID) -> None:
        self._session.add(GuardianLink(student_id=student_id, guardian_id=guardian_id))

    def is_guardian_of(self, guardian_id: uuid.UUID, student_id: uuid.UUID) -> bool:
        link = self._session.get(GuardianLink, student_id)
        return link is not None and link.guardian_id == guardian_id

    def list_students(
        self, guardian_id: uuid.UUID, *, born_after: date, after: uuid.UUID | None, limit: int
    ) -> list[Account]:
        statement = (
            select(Account)
            .join(GuardianLink, col(GuardianLink.student_id) == col(Account.id))
            .where(
                col(GuardianLink.guardian_id) == guardian_id,
                col(Account.date_of_birth) > born_after,
            )
            .order_by(col(Account.id))
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(col(Account.id) > after)
        return list(self._session.exec(statement))

    def has_current_students(self, guardian_id: uuid.UUID, *, born_after: date) -> bool:
        """Whether anyone under 18 still relies on this Guardian."""
        statement = (
            select(Account.id)
            .join(GuardianLink, col(GuardianLink.student_id) == col(Account.id))
            .where(
                col(GuardianLink.guardian_id) == guardian_id,
                col(Account.date_of_birth) > born_after,
                col(Account.deletion_requested_at).is_(None),
            )
            .limit(1)
        )
        return self._session.exec(statement).first() is not None

    def commit(self) -> None:
        self._session.commit()
