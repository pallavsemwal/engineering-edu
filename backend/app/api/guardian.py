import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.consent_access import ConsentDep
from app.api.signed_in import SignedIn
from app.services import consent as service

router = APIRouter(prefix="/v1/guardian", tags=["guardian"])


class LinkedStudentResponse(BaseModel):
    id: uuid.UUID
    name: str
    consent: service.Status


class LinkedStudentPage(BaseModel):
    items: list[LinkedStudentResponse]
    next: uuid.UUID | None = Field(description="Send as 'after' to get the next page")


@router.get("/students")
def list_students(
    guardian: SignedIn,
    consent: ConsentDep,
    after: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> LinkedStudentPage:
    """The students under 18 you approved."""
    students = service.list_students(consent, guardian, after=after, limit=limit + 1)
    page = [
        LinkedStudentResponse.model_validate(student, from_attributes=True)
        for student in students[:limit]
    ]
    return LinkedStudentPage(items=page, next=page[-1].id if len(students) > limit else None)


@router.delete("/students/{student_id}/consent", status_code=status.HTTP_204_NO_CONTENT)
def withdraw(student_id: uuid.UUID, guardian: SignedIn, consent: ConsentDep) -> None:
    """Withdraw consent. The student's access stops at once, and this can't be undone."""
    try:
        service.withdraw(consent, guardian, student_id)
    except service.StudentNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found.") from error
