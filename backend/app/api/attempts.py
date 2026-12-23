"""Solving Problems. No response here may hold an answer key, Hint or solution."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.api import plan_access
from app.api.plan_access import PlansDep
from app.api.student_access import ActiveStudent
from app.core.database import SessionDep
from app.core.storage import links_to
from app.models.attempts import Attempt, AttemptAnswer, AttemptStatus, Result
from app.repositories.attempts import AttemptRepository
from app.services import attempts as service
from app.services.content.images import question_images

router = APIRouter(prefix="/v1/student/attempts", tags=["attempts"])


def get_attempts(session: SessionDep) -> AttemptRepository:
    return AttemptRepository(session)


AttemptsDep = Annotated[AttemptRepository, Depends(get_attempts)]


def _once_each(options: list[str]) -> list[str]:
    if len(set(options)) < len(options):
        raise ValueError("listed twice")
    return options


class OpenRequest(BaseModel):
    problem: str = Field(max_length=200, description="The Problem's code, from the catalogue")


class WorkingRequest(BaseModel):
    text: str = Field(max_length=20_000)


class AnswerRequest(BaseModel):
    request_id: uuid.UUID = Field(
        description="Make a new one for each answer, and send the same one when trying again"
    )
    number: Decimal | None = Field(default=None, max_digits=30)
    options: (
        Annotated[
            list[Literal["A", "B", "C", "D"]], Field(min_length=1), AfterValidator(_once_each)
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def _one_kind(self) -> Self:
        if (self.number is None) == (self.options is None):
            raise ValueError("send a number or options")
        return self


class ImageResponse(BaseModel):
    link: str = Field(
        description="Where to load it. Stops working after a few minutes. If it starts with /, it"
        " is on this API's own address"
    )
    alt: str = Field(description="What the image shows, for screen readers")


class OptionResponse(BaseModel):
    key: str
    text: str
    image: ImageResponse | None


class ProblemResponse(BaseModel):
    code: str
    concept: str
    type: Literal["numeric", "mcq_single", "mcq_multi"]
    difficulty: int
    question: str
    images: list[ImageResponse] = Field(description="Shown with the question")
    unit: str | None = Field(description="Only for a numerical Problem")
    options: list[OptionResponse]


class AnswerResponse(BaseModel):
    id: uuid.UUID
    number: str | None
    options: list[str] | None
    result: Result
    created_at: datetime


class MarkedResponse(BaseModel):
    id: uuid.UUID
    result: Result = Field(description="partly_right: some right options, but not the exact set")
    status: AttemptStatus


class AttemptResponse(BaseModel):
    id: uuid.UUID
    status: AttemptStatus
    problem: ProblemResponse
    working: str
    answers: list[AnswerResponse] = Field(description="Oldest first, the latest 100")
    started_at: datetime
    last_active_at: datetime

    @classmethod
    def of(cls, opened: service.OpenedAttempt) -> Self:
        attempt, content = opened.attempt, opened.version.content
        # Links only to what the question shows. The other images give something away.
        shown = question_images(content)
        links = links_to({n: file for n, file in opened.version.images.items() if n in shown})

        def image(named: dict[str, str]) -> ImageResponse:
            return ImageResponse(link=links[named["file"]], alt=named["alt"])

        return cls(
            id=attempt.id,
            status=service.status_of(attempt),
            problem=ProblemResponse(
                code=attempt.problem_code,
                concept=attempt.concept_code,
                type=content["type"],
                difficulty=content["difficulty"],
                question=content["stem"],
                images=[image(each) for each in content["images"]],
                unit=content["answer"].get("unit"),
                options=[
                    OptionResponse(
                        key=option["key"],
                        text=option["text"],
                        image=image(option["image"]) if option["image"] else None,
                    )
                    for option in content.get("options", [])
                ],
            ),
            working=attempt.working,
            answers=[_answer(each) for each in opened.answers],
            started_at=attempt.started_at,
            last_active_at=attempt.last_active_at,
        )


class AttemptSummary(BaseModel):
    id: uuid.UUID
    problem: str
    concept: str
    status: AttemptStatus
    started_at: datetime
    last_active_at: datetime

    @classmethod
    def of(cls, attempt: Attempt) -> Self:
        return cls(
            id=attempt.id,
            problem=attempt.problem_code,
            concept=attempt.concept_code,
            status=service.status_of(attempt),
            started_at=attempt.started_at,
            last_active_at=attempt.last_active_at,
        )


class AttemptPage(BaseModel):
    items: list[AttemptSummary]
    next: uuid.UUID | None = Field(description="Send as 'after' to get the next page")


def _answer(answer: AttemptAnswer) -> AnswerResponse:
    return AnswerResponse.model_validate(answer, from_attributes=True)


@contextmanager
def _explained() -> Iterator[None]:
    try:
        with plan_access.explained():
            yield
    except service.ProblemNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Problem not found.") from error
    except service.AttemptNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found.") from error
    except service.NotOpen as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This Attempt is finished. Open the Problem again."
        ) from error
    except service.RequestReused as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This request ID was used for a different answer."
        ) from error
    except service.DoesNotFit as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "This answer doesn't fit the Problem."
        ) from error


@router.post("")
def open_problem(
    body: OpenRequest, student: ActiveStudent, attempts: AttemptsDep, plans: PlansDep
) -> AttemptResponse:
    """Open a Problem. Carries on with your open Attempt if there is one."""
    with _explained():
        return AttemptResponse.of(service.open_problem(attempts, plans, student.id, body.problem))


@router.get("")
def list_attempts(
    student: ActiveStudent,
    attempts: AttemptsDep,
    status: Literal["open"] | None = None,
    after: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AttemptPage:
    """Your Attempts, newest first."""
    found = service.list_attempts(
        attempts, student.id, only_open=status == "open", after=after, limit=limit + 1
    )
    page = [AttemptSummary.of(attempt) for attempt in found[:limit]]
    return AttemptPage(items=page, next=page[-1].id if len(found) > limit else None)


@router.get("/{attempt_id}")
def read_attempt(
    attempt_id: uuid.UUID, student: ActiveStudent, attempts: AttemptsDep, plans: PlansDep
) -> AttemptResponse:
    """The question, your working and your answers so far."""
    with _explained():
        return AttemptResponse.of(service.read_attempt(attempts, plans, student.id, attempt_id))


@router.put("/{attempt_id}/working", status_code=status.HTTP_204_NO_CONTENT)
def save_working(
    attempt_id: uuid.UUID,
    body: WorkingRequest,
    student: ActiveStudent,
    attempts: AttemptsDep,
    plans: PlansDep,
) -> None:
    """Save all of your typed working. Replaces what was saved before."""
    with _explained():
        service.save_working(attempts, plans, student.id, attempt_id, body.text)


@router.post("/{attempt_id}/answers")
def answer(
    attempt_id: uuid.UUID,
    body: AnswerRequest,
    student: ActiveStudent,
    attempts: AttemptsDep,
    plans: PlansDep,
) -> MarkedResponse:
    """Send an answer and have it marked. You can try until you are right."""
    with _explained():
        given, now = service.answer(
            attempts,
            plans,
            student.id,
            attempt_id,
            request_id=body.request_id,
            number=body.number,
            options=None if body.options is None else list(body.options),
        )
    return MarkedResponse(id=given.id, result=given.result, status=now)
