import uuid
from dataclasses import dataclass

from app.models.accounts import Account
from app.models.staff import Role, StaffRoleChange
from app.repositories.staff import StaffRepository

MAX_SHARED_ADDRESS = 20


class AccountNotFound(Exception):
    pass


class LastAdmin(Exception):
    """Without an admin, nobody could give roles any more."""


@dataclass(frozen=True)
class StaffMember:
    account: Account
    roles: list[Role]


def roles_of(staff: StaffRepository, account_id: uuid.UUID) -> list[Role]:
    return staff.roles_of([account_id]).get(account_id, [])


def find_by_email(staff: StaffRepository, email: str) -> list[StaffMember]:
    """Everyone with this address, staff or not. An address can pass from one person to another."""
    return _with_roles(staff, staff.find_accounts(email.strip(), limit=MAX_SHARED_ADDRESS))


def list_staff(staff: StaffRepository, *, after: uuid.UUID | None, limit: int) -> list[StaffMember]:
    return _with_roles(staff, staff.list_accounts_with_roles(after=after, limit=limit))


def list_changes(staff: StaffRepository, *, after: int | None, limit: int) -> list[StaffRoleChange]:
    return staff.list_changes(after=after, limit=limit)


def give_role(
    staff: StaffRepository, account_id: uuid.UUID, role: Role, *, changed_by: uuid.UUID | None
) -> None:
    """Give someone a role. changed_by is None when it's done from the command line."""
    account = staff.get_account(account_id, lock=True)
    if account is None or account.deletion_requested_at is not None:
        raise AccountNotFound
    if staff.give(account_id, role):
        _record(staff, account_id, role, "given", changed_by)
    staff.commit()


def remove_role(
    staff: StaffRepository, account_id: uuid.UUID, role: Role, *, changed_by: uuid.UUID
) -> None:
    _remove(staff, account_id, role, changed_by)
    staff.commit()


def remove_own_roles(staff: StaffRepository, account_id: uuid.UUID) -> None:
    """For someone who is deleting their account. The caller commits."""
    for role in roles_of(staff, account_id):
        _remove(staff, account_id, role, changed_by=account_id)


def _remove(
    staff: StaffRepository, account_id: uuid.UUID, role: Role, changed_by: uuid.UUID
) -> None:
    if role == Role.ADMIN and staff.lock_admins() == {account_id}:
        raise LastAdmin
    if staff.remove(account_id, role):
        _record(staff, account_id, role, "removed", changed_by)


def _record(
    staff: StaffRepository,
    account_id: uuid.UUID,
    role: Role,
    change: str,
    changed_by: uuid.UUID | None,
) -> None:
    staff.add_change(
        StaffRoleChange(account_id=account_id, role=role, change=change, changed_by=changed_by)
    )


def _with_roles(staff: StaffRepository, accounts: list[Account]) -> list[StaffMember]:
    roles = staff.roles_of(account.id for account in accounts)
    return [StaffMember(account, roles.get(account.id, [])) for account in accounts]
