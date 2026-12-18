"""Who may use a staff endpoint.

Put every staff endpoint under /v1/staff on a router with one of these:
    router = APIRouter(prefix="/v1/staff/...", dependencies=[needs_role(Role.APPROVER)])
Roles are read on every request, so removing one works at once.
"""

from typing import Annotated, Any

from fastapi import Depends, HTTPException, status

from app.api.signed_in import SignedIn
from app.core.database import SessionDep
from app.models.staff import Role
from app.repositories.staff import StaffRepository
from app.services.staff import roles_of


def get_staff(session: SessionDep) -> StaffRepository:
    return StaffRepository(session)


StaffDep = Annotated[StaffRepository, Depends(get_staff)]


def get_own_roles(account: SignedIn, staff: StaffDep) -> list[Role]:
    return roles_of(staff, account.id)


OwnRoles = Annotated[list[Role], Depends(get_own_roles)]


def needs_role(*allowed: Role) -> Any:
    """Refuse anyone who has none of these roles. With no arguments, any role is enough."""

    def check(roles: OwnRoles) -> None:
        if not set(roles) & set(allowed or Role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You don't have access to this.")

    return Depends(check)
