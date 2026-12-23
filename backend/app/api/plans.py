import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, status
from pydantic import AfterValidator, BaseModel, Field

from app.api.catalogue import CATALOGUE
from app.api.plan_access import PlansDep, explained
from app.api.signed_in import SignedIn
from app.api.staff_access import needs_role
from app.api.student_access import ActiveStudent
from app.core.cache import CacheDep
from app.models.staff import Role
from app.repositories.plans import PlanRepository
from app.services import plans as service
from app.services.accounts import today_in_india

students = APIRouter(prefix="/v1/student", tags=["plans"])
approvers = APIRouter(prefix="/v1/staff", tags=["plans"], dependencies=[needs_role(Role.APPROVER)])
admins = APIRouter(prefix="/v1/staff", tags=["plans"], dependencies=[needs_role(Role.ADMIN)])


def _not_past(value: date) -> date:
    if value < today_in_india():
        raise ValueError("in the past")
    return value


class PlanResponse(BaseModel):
    plan: Literal["free", "premium"]
    premium_until: datetime | None

    @classmethod
    def of(cls, plans: PlanRepository, account_id: uuid.UUID) -> Self:
        until = service.premium_until(plans, account_id)
        return cls(plan="premium" if until else "free", premium_until=until)


class PremiumChangeResponse(BaseModel):
    change: Literal["granted", "ended"]
    ends_on: date | None = Field(description="The last day of Premium. Empty when ended early")
    changed_by: uuid.UUID
    created_at: datetime


class PremiumResponse(PlanResponse):
    changes: list[PremiumChangeResponse] = Field(description="Newest first, at most 50")


class GrantRequest(BaseModel):
    ends_on: Annotated[date, AfterValidator(_not_past)] = Field(
        description="The last day of Premium, in India"
    )


class FreeRequest(BaseModel):
    free: bool


class FreeChangeResponse(BaseModel):
    free: bool
    changed_by: uuid.UUID
    created_at: datetime


class FreeResponse(BaseModel):
    free: bool
    changes: list[FreeChangeResponse] = Field(description="Newest first, at most 50")


@students.get("/plan")
def read_plan(student: ActiveStudent, plans: PlansDep) -> PlanResponse:
    """Your plan, and when Premium ends."""
    return PlanResponse.of(plans, student.id)


@approvers.get("/concepts/{concept}/free")
def read_free(concept: str, plans: PlansDep) -> FreeResponse:
    """Whether free students can use this Concept, and who changed that."""
    with explained():
        setting = service.free_setting(plans, concept)
    return FreeResponse(
        free=setting.free,
        changes=[
            FreeChangeResponse.model_validate(change, from_attributes=True)
            for change in setting.changes
        ],
    )


@approvers.put("/concepts/{concept}/free", status_code=status.HTTP_204_NO_CONTENT)
def set_free(
    concept: str, body: FreeRequest, approver: SignedIn, plans: PlansDep, cache: CacheDep
) -> None:
    """Let free students use this Concept, or stop them. Works at once."""
    with explained():
        service.set_free(plans, concept, body.free, changed_by=approver.id)
    cache.forget(CATALOGUE)


@admins.get("/students/{account_id}/premium")
def read_premium(account_id: uuid.UUID, plans: PlansDep) -> PremiumResponse:
    """A student's plan, and every change to it."""
    with explained():
        changes = service.premium_changes(plans, account_id)
    plan = PlanResponse.of(plans, account_id)
    return PremiumResponse(
        **plan.model_dump(),
        changes=[
            PremiumChangeResponse.model_validate(change, from_attributes=True) for change in changes
        ],
    )


@admins.put("/students/{account_id}/premium", status_code=status.HTTP_204_NO_CONTENT)
def grant_premium(
    account_id: uuid.UUID, body: GrantRequest, admin: SignedIn, plans: PlansDep
) -> None:
    """Give Premium until the end of a day in India. Replaces any earlier end."""
    with explained():
        service.grant_premium(plans, account_id, body.ends_on, changed_by=admin.id)


@admins.delete("/students/{account_id}/premium", status_code=status.HTTP_204_NO_CONTENT)
def end_premium(account_id: uuid.UUID, admin: SignedIn, plans: PlansDep) -> None:
    """End Premium now."""
    with explained():
        service.end_premium(plans, account_id, changed_by=admin.id)
