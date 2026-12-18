import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.signed_in import SignedIn
from app.api.staff_access import OwnRoles, StaffDep, needs_role
from app.models.staff import Role
from app.services import staff as service

any_staff = APIRouter(prefix="/v1/staff", tags=["staff"], dependencies=[needs_role()])
admins = APIRouter(prefix="/v1/staff", tags=["staff"], dependencies=[needs_role(Role.ADMIN)])

PageSize = Annotated[int, Query(ge=1, le=100)]


class OwnRolesResponse(BaseModel):
    roles: list[Role]


class StaffMemberResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    roles: list[Role]

    @classmethod
    def of(cls, member: service.StaffMember) -> Self:
        account = member.account
        return cls(id=account.id, name=account.name, email=account.email, roles=member.roles)


class StaffPage(BaseModel):
    items: list[StaffMemberResponse]
    next: uuid.UUID | None = Field(description="Send as 'after' to get the next page")


class FindRequest(BaseModel):
    email: str = Field(max_length=320)


class FoundAccounts(BaseModel):
    items: list[StaffMemberResponse]


class RoleChangeResponse(BaseModel):
    id: int
    account_id: uuid.UUID
    role: Role
    change: Literal["given", "removed"]
    changed_by: uuid.UUID | None = Field(description="Empty when done from the command line")
    created_at: datetime


class RoleChangePage(BaseModel):
    items: list[RoleChangeResponse]
    next: int | None = Field(description="Send as 'after' to get the next page")


@any_staff.get("/me")
def read_own_roles(roles: OwnRoles) -> OwnRolesResponse:
    """Your own roles. Refused if you have none."""
    return OwnRolesResponse(roles=roles)


@admins.get("")
def list_staff(staff: StaffDep, after: uuid.UUID | None = None, limit: PageSize = 50) -> StaffPage:
    """Everyone who has a role."""
    members = service.list_staff(staff, after=after, limit=limit + 1)
    page = [StaffMemberResponse.of(member) for member in members[:limit]]
    return StaffPage(items=page, next=page[-1].id if len(members) > limit else None)


@admins.post("/find")
def find_account(body: FindRequest, staff: StaffDep) -> FoundAccounts:
    """Find the account to give a role to. They must have signed in once.

    A POST, so the address doesn't end up in logs or browser history.
    """
    members = service.find_by_email(staff, body.email)
    return FoundAccounts(items=[StaffMemberResponse.of(member) for member in members])


@admins.get("/changes")
def list_changes(staff: StaffDep, after: int | None = None, limit: PageSize = 50) -> RoleChangePage:
    """Every role given or removed, newest first."""
    changes = service.list_changes(staff, after=after, limit=limit + 1)
    page = [
        RoleChangeResponse.model_validate(change, from_attributes=True)
        for change in changes[:limit]
    ]
    return RoleChangePage(items=page, next=page[-1].id if len(changes) > limit else None)


@admins.put("/{account_id}/roles/{role}", status_code=status.HTTP_204_NO_CONTENT)
def give_role(account_id: uuid.UUID, role: Role, admin: SignedIn, staff: StaffDep) -> None:
    try:
        service.give_role(staff, account_id, role, changed_by=admin.id)
    except service.AccountNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found.") from error


@admins.delete("/{account_id}/roles/{role}", status_code=status.HTTP_204_NO_CONTENT)
def remove_role(account_id: uuid.UUID, role: Role, admin: SignedIn, staff: StaffDep) -> None:
    """Remove a role. The last admin can't be removed."""
    try:
        service.remove_role(staff, account_id, role, changed_by=admin.id)
    except service.LastAdmin as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "There must always be at least one admin."
        ) from error
