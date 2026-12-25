"""Remembers how the tutor made its latest replies, so that a developer can see why.

It watches the real tutor and changes nothing about it. Records hold conversations, so they stay in
memory, and the app only records when PROVEIT_ENV is local.
"""

import time
import uuid
from collections import deque
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from sqlalchemy import Engine

from app.core.config import settings
from app.llm.gateway import Job, LLMError, LLMGateway, Message, Reply, StreamedReply
from app.services.tutor.choice import SAFE_CHOICE, Action, Choice
from app.services.tutor.conversation import NewTurn, NextStep
from app.services.tutor.desk import TutorDesk
from app.services.tutor.events import Event, Finished
from app.services.tutor.graph import STOPPED, STOPPED_WITH_HINTS

KEPT = 200  # replies, over all students


@dataclass
class Call:
    """One request to an AI."""

    job: Job
    provider: str
    model: str
    instructions: str
    messages: list[Message]
    answer: str = ""
    error: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_inr: float | None = None
    duration_ms: int = 0


@dataclass
class TurnRecord:
    turn_id: uuid.UUID
    student_id: uuid.UUID
    attempt_id: uuid.UUID
    allowed: list[Action]
    calls: list[Call] = field(default_factory=list)
    choice: Choice | None = None
    fell_back: bool = False  # the AI gave no choice that is allowed
    reply: str = ""
    stopped: bool = False  # the answer check held something back
    failed: bool = False


_current: ContextVar[TurnRecord] = ContextVar("current_turn")


class RecordingGateway(LLMGateway):
    """Passes every request on to the real gateway."""

    def __init__(self, gateway: LLMGateway) -> None:
        self._gateway = gateway

    async def ask(
        self,
        job: Job,
        messages: Sequence[Message],
        *,
        instructions: str = "",
        max_output_tokens: int = 4096,
    ) -> Reply:
        with _recorded(job, messages, instructions) as call:
            reply = await self._gateway.ask(
                job, messages, instructions=instructions, max_output_tokens=max_output_tokens
            )
            call.answer = reply.text
            _add_usage(call, reply)
            return reply

    @asynccontextmanager
    async def stream(
        self,
        job: Job,
        messages: Sequence[Message],
        *,
        instructions: str = "",
        max_output_tokens: int = 4096,
    ) -> AsyncIterator[StreamedReply]:
        with _recorded(job, messages, instructions) as call:
            async with self._gateway.stream(
                job, messages, instructions=instructions, max_output_tokens=max_output_tokens
            ) as reply:
                reply.pieces = _copied(reply.pieces, call)
                yield reply
                if reply.finished is not None:
                    _add_usage(call, reply.finished)


class RecordingDesk(TutorDesk):
    def __init__(self, engine: Engine, gateway: LLMGateway) -> None:
        super().__init__(engine, RecordingGateway(gateway))
        self._records: deque[TurnRecord] = deque(maxlen=KEPT)

    def records(self, attempt_id: uuid.UUID) -> list[TurnRecord]:
        """Oldest first."""
        return [record for record in self._records if record.attempt_id == attempt_id]

    async def reply(self, turn: NewTurn) -> AsyncIterator[Event]:
        record = TurnRecord(turn.id, turn.student_id, turn.attempt_id, turn.options.actions)
        self._records.append(record)
        _current.set(record)  # the task that writes the reply starts with a copy of this
        async for event in super().reply(turn):
            yield event

    async def _take_step(self, turn: NewTurn, choice: Choice) -> NextStep:
        record = _current.get()
        record.choice, record.fell_back = choice, choice is SAFE_CHOICE
        return await super()._take_step(turn, choice)

    def _finish(self, turn: NewTurn, reply: str, *, failed: bool) -> Finished:
        record = _current.get()
        record.reply, record.failed = reply, failed
        record.stopped = reply.endswith((STOPPED, STOPPED_WITH_HINTS))
        return super()._finish(turn, reply, failed=failed)


@contextmanager
def _recorded(job: Job, messages: Sequence[Message], instructions: str) -> Iterator[Call]:
    model = settings.model_for(job)
    call = Call(job, model.provider, model.model, instructions, list(messages))
    _current.get().calls.append(call)
    started = time.perf_counter()
    try:
        yield call
    except LLMError as error:
        call.error = error.reason
        raise
    finally:
        call.duration_ms = round((time.perf_counter() - started) * 1000)


async def _copied(pieces: AsyncIterator[str], call: Call) -> AsyncIterator[str]:
    async for piece in pieces:
        call.answer += piece
        yield piece


def _add_usage(call: Call, reply: Reply) -> None:
    call.input_tokens, call.output_tokens = reply.input_tokens, reply.output_tokens
    call.cost_inr = None if reply.cost_inr is None else float(reply.cost_inr)
