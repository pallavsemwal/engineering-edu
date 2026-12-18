import uuid
from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models.accounts import Account
from app.models.staff import Role, StaffRole, StaffRoleChange


class StaffRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_account(self, account_id: uuid.UUID, *, lock: bool = False) -> Account | None:
        return self._session.get(
            Account, account_id, with_for_update=lock or None, populate_existing=lock
        )

    def find_accounts(self, email: str, *, limit: int) -> list[Account]:
        statement = (
            select(Account)
            .where(func.lower(col(Account.email)) == email.lower())
            .order_by(col(Account.created_at).desc())
            .limit(limit)
        )
        return list(self._session.exec(statement))

    def list_accounts_with_roles(self, *, after: uuid.UUID | None, limit: int) -> list[Account]:
        statement = (
            select(Account)
            .where(col(Account.id).in_(select(StaffRole.account_id)))
            .order_by(col(Account.id))
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(col(Account.id) > after)
        return list(self._session.exec(statement))

    def roles_of(self, account_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, list[Role]]:
        rows = self._session.exec(
            select(StaffRole)
            .where(col(StaffRole.account_id).in_(list(account_ids)))
            .order_by(col(StaffRole.role))
        )
        roles: dict[uuid.UUID, list[Role]] = defaultdict(list)
        for row in rows:
            roles[row.account_id].append(Role(row.role))
        return roles

    def give(self, account_id: uuid.UUID, role: Role) -> bool:
        """Returns whether anything changed."""
        statement = (
            insert(StaffRole)
            .values(account_id=account_id, role=role)
            .on_conflict_do_nothing()
            .returning(col(StaffRole.account_id))
        )
        return self._session.execute(statement).first() is not None

    def remove(self, account_id: uuid.UUID, role: Role) -> bool:
        """Returns whether anything changed."""
        statement = (
            delete(StaffRole)
            .where(col(StaffRole.account_id) == account_id, col(StaffRole.role) == role)
            .returning(col(StaffRole.account_id))
        )
        return self._session.execute(statement).first() is not None

    def lock_admins(self) -> set[uuid.UUID]:
        """The current admins. Anyone else who calls this waits until we commit."""
        statement = (
            select(StaffRole.account_id)
            .where(col(StaffRole.role) == Role.ADMIN)
            .order_by(col(StaffRole.account_id))
            .with_for_update()
        )
        return set(self._session.exec(statement))

    def add_change(self, change: StaffRoleChange) -> None:
        self._session.add(change)

    def list_changes(self, *, after: int | None, limit: int) -> list[StaffRoleChange]:
        """Newest first."""
        statement = select(StaffRoleChange).order_by(col(StaffRoleChange.id).desc()).limit(limit)
        if after is not None:
            statement = statement.where(col(StaffRoleChange.id) < after)
        return list(self._session.exec(statement))

    def commit(self) -> None:
        self._session.commit()
