"""Talking to the tutor about an Attempt."""

import json
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import AfterValidator, BaseModel, Field

from app.api.attempts import AttemptsDep, explained
from app.api.plan_access import PlansDep
from app.api.student_access import ActiveStudent
from app.core.config import settings
from app.core.database import SessionDep
from app.core.rate_limit import MINUTE, seconds_to_wait
from app.models.tutor import TurnStatus, TutorTurn
from app.repositories.tutor import TutorRepository
from app.services.tutor import conversation as service
from app.services.tutor.briefing import OPENING
from app.services.tutor.desk import INTERRUPTED, Event, Failed, Finished, Said, TutorDesk

router = APIRouter(prefix="/v1/student/attempts/{attempt_id}/tutor", tags=["tutor"])


def get_tutor(session: SessionDep) -> TutorRepository:
    return TutorRepository(session)


TutorDep = Annotated[TutorRepository, Depends(get_tutor)]


def _usable(text: str) -> str:
    if not text.strip():
        raise ValueError("is empty")
    if len(text) > settings.tutor_message_length:
        raise ValueError("is too long")
    if "\x00" in text:  # Postgres can't store it
        raise ValueError("has a character that can't be saved")
    return text


class MessageRequest(BaseModel):
    request_id: uuid.UUID = Field(
        description="Make a new one for each message, and send the same one when trying again"
    )
    text: Annotated[str, AfterValidator(_usable)] = Field(description="Up to 2,000 characters")


class TurnResponse(BaseModel):
    id: uuid.UUID
    text: str
    reply: str = Field(description="Can be empty or unfinished unless the status is done")
    status: TurnStatus
    sent_at: datetime

    @classmethod
    def of(cls, turn: TutorTurn) -> "TurnResponse":
        return cls(
            id=turn.id,
            text=turn.text,
            reply=turn.reply,
            status=service.status_of_turn(turn),
            sent_at=turn.created_at,
        )


class ConversationPage(BaseModel):
    opening: str = Field(description="Show it first, above every turn")
    items: list[TurnResponse]
    next: uuid.UUID | None = Field(description="Send as 'after' to get older turns")


@router.get("/messages")
def read_conversation(
    attempt_id: uuid.UUID,
    student: ActiveStudent,
    tutor: TutorDep,
    attempts: AttemptsDep,
    plans: PlansDep,
    after: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ConversationPage:
    """The opening line and past turns, newest first."""
    with explained():
        found = service.read_conversation(
            tutor, attempts, plans, student.id, attempt_id, after=after, limit=limit + 1
        )
    page = [TurnResponse.of(turn) for turn in found[:limit]]
    return ConversationPage(
        opening=OPENING, items=page, next=page[-1].id if len(found) > limit else None
    )


@router.post(
    "/messages",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def send_message(
    request: Request,
    attempt_id: uuid.UUID,
    body: MessageRequest,
    student: ActiveStudent,
    tutor: TutorDep,
    attempts: AttemptsDep,
    plans: PlansDep,
) -> StreamingResponse:
    """Send a message and receive the reply as it is written, as server-sent events.

    `text` has the next sentence. `done` or `error` comes last.
    """
    await _limit(request, student.id)

    def begin() -> service.NewTurn | service.SavedTurn:
        with explained(), _explained():
            return service.begin_turn(
                tutor,
                attempts,
                plans,
                student.id,
                attempt_id,
                request_id=body.request_id,
                text=body.text,
            )

    turn = await run_in_threadpool(begin)
    desk: TutorDesk = request.app.state.tutor
    events = _again(turn) if isinstance(turn, service.SavedTurn) else desk.reply(turn)
    return StreamingResponse(
        _as_text(turn.id, events),
        media_type="text/event-stream",
        # X-Accel-Buffering stops nginx from holding the reply back until it is finished.
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@contextmanager
def _explained() -> Iterator[None]:
    try:
        yield
    except service.StillWriting as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The tutor is still replying. Wait for it to finish."
        ) from error
    except service.RequestReused as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This request ID was used for a different message."
        ) from error


async def _limit(request: Request, student_id: uuid.UUID) -> None:
    wait = await seconds_to_wait(
        request.app.state.redis,
        f"tutor:{student_id}",
        limit=settings.tutor_messages_per_minute,
        window=MINUTE,
    )
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many messages. Please wait a minute and try again.",
            headers={"Retry-After": str(wait)},
        )


async def _again(turn: service.SavedTurn) -> AsyncIterator[Event]:
    yield Said(turn.reply)
    yield Failed(INTERRUPTED) if turn.failed else Finished(turn.assisted)


async def _as_text(turn_id: uuid.UUID, events: AsyncIterator[Event]) -> AsyncIterator[str]:
    async for event in events:
        match event:
            case Said(text):
                yield _event("text", {"text": text})
            case Finished(assisted):
                yield _event("done", {"id": str(turn_id), "assisted": assisted})
            case Failed(message):
                yield _event("error", {"message": message})


def _event(name: str, data: dict[str, object]) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"
