"""The shared check for anything that uses a Concept.

Learning endpoints with a Concept in their address take `concept: UsableConcept`. Others call
`check_access` in app/services/plans.py through `explained()`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends, HTTPException, Path, status

from app.api.student_access import ActiveStudent
from app.core.database import SessionDep
from app.repositories.plans import PlanRepository
from app.services import plans as service


def get_plans(session: SessionDep) -> PlanRepository:
    return PlanRepository(session)


PlansDep = Annotated[PlanRepository, Depends(get_plans)]


@contextmanager
def explained() -> Iterator[None]:
    try:
        yield
    except service.AccountNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found.") from error
    except service.ConceptNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Concept not found.") from error
    except service.NeedsPremium as error:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED, "This Concept needs Premium."
        ) from error


def get_usable_concept(
    concept: Annotated[str, Path(max_length=200)], student: ActiveStudent, plans: PlansDep
) -> str:
    with explained():
        service.check_access(plans, student.id, concept)
    return concept


UsableConcept = Annotated[str, Depends(get_usable_concept)]
