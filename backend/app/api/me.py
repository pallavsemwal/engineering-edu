import uuid
from datetime import date
from typing import Annotated, Self

from fastapi import APIRouter, HTTPException, status
from pydantic import AfterValidator, BaseModel

from app.api.consent_access import ConsentDep
from app.api.signed_in import AccountsDep, SignedIn
from app.models.accounts import Account
from app.repositories.consent import ConsentRepository
from app.services import accounts as service
from app.services.accounts import DateOfBirthAlreadySet
from app.services.consent import NextStep, next_step

router = APIRouter(prefix="/v1/me", tags=["profile"])


def _possible_date_of_birth(value: date) -> date:
    if not date(1900, 1, 1) <= value < service.today_in_india():
        raise ValueError("not a possible date of birth")
    return value


class ProfileResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    date_of_birth: date | None
    next_step: NextStep | None

    @classmethod
    def of(cls, account: Account, consent: ConsentRepository) -> Self:
        return cls(
            id=account.id,
            name=account.name,
            email=account.email,
            date_of_birth=account.date_of_birth,
            next_step=next_step(consent, account),
        )


class DateOfBirthRequest(BaseModel):
    date_of_birth: Annotated[date, AfterValidator(_possible_date_of_birth)]


@router.get("")
def read_profile(account: SignedIn, consent: ConsentDep) -> ProfileResponse:
    """Your own profile, and what is left to do before you can start."""
    return ProfileResponse.of(account, consent)


@router.put("/date-of-birth")
def set_date_of_birth(
    body: DateOfBirthRequest, account: SignedIn, accounts: AccountsDep, consent: ConsentDep
) -> ProfileResponse:
    """Give your date of birth. This can be done only once."""
    try:
        service.set_date_of_birth(accounts, account.id, body.date_of_birth)
    except DateOfBirthAlreadySet as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Your date of birth is already set and can't be changed."
        ) from error
    return ProfileResponse.of(account, consent)
