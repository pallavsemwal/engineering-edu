"""For trying the tutor by hand, and seeing why it did what it did. Only when the env is local."""

import uuid
from typing import Literal

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field

from app.api.attempts import AttemptsDep, explained
from app.api.catalogue import CATALOGUE
from app.api.consent_access import ConsentDep
from app.api.content import ContentDep
from app.api.plan_access import PlansDep
from app.api.reviews import ReviewsDep
from app.api.signed_in import AccountsDep
from app.api.student_access import ActiveStudent
from app.core.cache import CacheDep
from app.core.config import settings
from app.services.attempts import find_own
from app.services.playground import setup
from app.services.playground.recorder import RecordingDesk, TurnRecord
from app.services.tutor.choice import Action, Choice

router = APIRouter(prefix="/dev/tutor", include_in_schema=False)

TutorJob = Literal["tutor_decide", "tutor"]


class ModelResponse(BaseModel):
    job: TutorJob
    provider: str
    model: str


class StudentResponse(BaseModel):
    session_token: str
    models: list[ModelResponse]


class MessageResponse(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class CallResponse(ModelResponse):
    instructions: str
    messages: list[MessageResponse]
    answer: str
    error: str | None = Field(description="Why there was no usable answer")
    input_tokens: int | None
    output_tokens: int | None
    cost_inr: float | None
    duration_ms: int


class RecordResponse(BaseModel):
    turn_id: uuid.UUID
    allowed: list[Action]
    choice: Choice | None
    fell_back: bool = Field(description="The AI gave no choice that is allowed")
    calls: list[CallResponse]
    reply: str = Field(description="What the student received")
    stopped: bool = Field(description="The answer check held something back")
    failed: bool

    @classmethod
    def of(cls, record: TurnRecord) -> "RecordResponse":
        return cls.model_validate(record, from_attributes=True)


class Records(BaseModel):
    items: list[RecordResponse] = Field(description="Oldest first. Gone when the app restarts")


@router.post("/students", status_code=status.HTTP_201_CREATED)
def make_student(accounts: AccountsDep, consent: ConsentDep, plans: PlansDep) -> StudentResponse:
    """A made-up student with Premium, already signed in."""
    session = setup.make_student(accounts, consent, plans)
    jobs: tuple[TutorJob, ...] = ("tutor_decide", "tutor")
    return StudentResponse(
        session_token=session.token,
        models=[
            ModelResponse(job=job, provider=model.provider, model=model.model)
            for job in jobs
            for model in [settings.model_for(job)]
        ],
    )


@router.post("/samples", status_code=status.HTTP_204_NO_CONTENT)
def load_samples(
    request: Request,
    accounts: AccountsDep,
    content: ContentDep,
    reviews: ReviewsDep,
    cache: CacheDep,
) -> None:
    """Sample Problems that students can use at once."""
    setup.load_samples(request.app.state.engine, accounts, content, reviews)
    cache.forget(CATALOGUE)


@router.get("/attempts/{attempt_id}/records")
def read_records(
    request: Request,
    attempt_id: uuid.UUID,
    student: ActiveStudent,
    attempts: AttemptsDep,
    plans: PlansDep,
) -> Records:
    """How each reply in your own Attempt was made."""
    with explained():
        find_own(attempts, plans, student.id, attempt_id)
    desk: RecordingDesk = request.app.state.tutor
    return Records(items=[RecordResponse.of(record) for record in desk.records(attempt_id)])
