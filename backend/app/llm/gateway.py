"""The only way to ask an AI model for anything.

    async with open_gateway() as gateway:
        reply = await gateway.ask("tutor", messages, instructions="...")

or, to get the text as it is written:

        async with gateway.stream("tutor", messages, instructions="...") as reply:
            async for piece in reply: ...
        reply.finished  # the whole reply, with its tokens and cost

Settings decide which provider and model each job uses. The gateway retries temporary failures and
records every request's model, tokens, cost and time, but never the conversation.
"""

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import httpx
import structlog
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.core.config import ModelSettings, settings
from app.core.database import CONNECT_TIMEOUT_SECONDS
from app.llm.providers import PROVIDERS, Answer, Message, Piece, Question
from app.models.llm import LLMRequest
from app.repositories.llm_requests import LLMRequestRepository

__all__ = ["LLMError", "LLMGateway", "Message", "Reply", "StreamedReply", "open_gateway"]

Job = Literal["tutor", "tutor_decide", "draft", "check"]
Reason = Literal["unavailable", "rejected", "no_reply"]

MAX_TRIES = 3
TEMPORARY_STATUSES = (408, 429)
STAND_IN_REPLY = "This is a stand-in reply. No AI model is set up for this job."

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Reply:
    text: str
    cut_short: bool  # the model reached max_output_tokens
    # Unknown when a service doesn't say what a stream used.
    input_tokens: int | None
    output_tokens: int | None
    cost_inr: Decimal | None


class LLMError(Exception):
    """No usable reply.

    unavailable: the provider was down, busy or too slow, even after retries.
    rejected: the provider refused the request, usually because of a wrong key or model name.
    no_reply: the provider answered with nothing, for example because of its safety filter.
    """

    def __init__(self, reason: Reason, *, status: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


class StreamedReply:
    """Loop over it to get the text as it is written. Afterwards, `finished` has the whole reply."""

    pieces: AsyncIterator[str]
    finished: Reply | None = None

    def __aiter__(self) -> AsyncIterator[str]:
        return self.pieces


class LLMGateway:
    def __init__(self, http: httpx.AsyncClient, engine: Engine) -> None:
        self._http = http
        self._engine = engine

    async def ask(
        self,
        job: Job,
        messages: Sequence[Message],
        *,
        instructions: str = "",
        max_output_tokens: int = 4096,  # includes hidden thinking, so keep it generous
    ) -> Reply:
        """Get a reply from the model set for this job. Raises LLMError."""
        model = settings.model_for(job)
        question = Question(list(messages), instructions, max_output_tokens)
        record = LLMRequest(job=job, provider=model.provider, model=model.model, outcome="ok")
        started = time.perf_counter()
        status = None
        try:
            answer = await self._ask_with_retries(model, question, record)
            record.input_tokens = answer.input_tokens
            record.output_tokens = answer.output_tokens
            record.cost_inr = _cost(model, answer.input_tokens, answer.output_tokens)
            if not answer.text.strip():
                raise LLMError("no_reply")
            return Reply(
                text=answer.text,
                cut_short=answer.cut_short,
                input_tokens=answer.input_tokens,
                output_tokens=answer.output_tokens,
                cost_inr=record.cost_inr,
            )
        except LLMError as error:
            record.outcome, status = error.reason, error.status
            raise
        except BaseException:  # a bug, or the caller stopped waiting
            record.outcome = "interrupted"
            raise
        finally:
            record.duration_ms = round((time.perf_counter() - started) * 1000)
            _log(record, status)
            await asyncio.shield(asyncio.to_thread(self._save, record))

    @asynccontextmanager
    async def stream(
        self,
        job: Job,
        messages: Sequence[Message],
        *,
        instructions: str = "",
        max_output_tokens: int = 4096,  # includes hidden thinking, so keep it generous
    ) -> AsyncIterator[StreamedReply]:
        """Get a reply piece by piece. Leave the block early to stop the provider.

        Raises LLMError while looping, perhaps after some text. It tries again only if no text
        has arrived, because a second try would say something different.
        """
        model = settings.model_for(job)
        question = Question(list(messages), instructions, max_output_tokens)
        record = LLMRequest(
            job=job, provider=model.provider, model=model.model, outcome="interrupted"
        )
        reply = StreamedReply()
        pieces = self._stream_with_retries(model, question, record, reply)
        reply.pieces = pieces
        started = time.perf_counter()
        status = None
        try:
            async with aclosing(pieces):
                yield reply
            if reply.finished is not None:
                record.outcome = "ok"
        except LLMError as error:
            record.outcome, status = error.reason, error.status
            raise
        finally:
            record.duration_ms = round((time.perf_counter() - started) * 1000)
            _log(record, status)
            await asyncio.shield(asyncio.to_thread(self._save, record))

    async def _stream_with_retries(
        self, model: ModelSettings, question: Question, record: LLMRequest, reply: StreamedReply
    ) -> AsyncGenerator[str]:
        if model.provider == "stand-in":
            record.tries = 1
            record.input_tokens = record.output_tokens = 0
            record.cost_inr = Decimal(0)
            for word in STAND_IN_REPLY.split(" "):
                yield word if word == "This" else f" {word}"
            reply.finished = Reply(STAND_IN_REPLY, False, 0, 0, Decimal(0))
            return
        text = ""
        ending: Piece | None = None
        while ending is None:
            record.tries += 1
            try:
                async with aclosing(self._stream_once(model, question)) as events:
                    async for event in events:
                        if event.text:
                            text += event.text
                            yield event.text
                        if event.input_tokens is not None:
                            record.input_tokens = event.input_tokens
                            record.output_tokens = event.output_tokens
                            record.cost_inr = _cost(
                                model, event.input_tokens, event.output_tokens or 0
                            )
                        if event.ending is not None:
                            ending = event
                if ending is None:  # the connection closed before the reply was finished
                    raise LLMError("unavailable")
            except LLMError as error:
                if text or error.reason != "unavailable" or record.tries == MAX_TRIES:
                    raise
                await asyncio.sleep(settings.llm_retry_seconds * 2 ** (record.tries - 1))
        if ending.ending == "refused" or not text.strip():
            raise LLMError("no_reply")
        reply.finished = Reply(
            text=text,
            cut_short=ending.ending == "cut_short",
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            cost_inr=record.cost_inr,
        )

    async def _stream_once(self, model: ModelSettings, question: Question) -> AsyncGenerator[Piece]:
        provider = PROVIDERS[model.provider]
        request = provider.build_stream(model, settings.key_for(model), question)
        limit = settings.llm_timeout_seconds  # for each wait, so a long reply is fine
        try:
            async with self._http.stream(
                "POST",
                request.url,
                headers=request.headers,
                json=request.body,
                timeout=httpx.Timeout(limit),
            ) as response:
                _check_status(response.status_code)
                async for line in response.aiter_lines():
                    if line.startswith("data:"):
                        yield provider.read_event(line.removeprefix("data:").strip())
        except (httpx.TransportError, ValueError) as error:
            raise LLMError("unavailable") from error

    async def _ask_with_retries(
        self, model: ModelSettings, question: Question, record: LLMRequest
    ) -> Answer:
        if model.provider == "stand-in":
            record.tries = 1
            return Answer(STAND_IN_REPLY, cut_short=False, input_tokens=0, output_tokens=0)
        while True:
            record.tries += 1
            try:
                return await self._ask_once(model, question)
            except LLMError as error:
                if error.reason != "unavailable" or record.tries == MAX_TRIES:
                    raise
            await asyncio.sleep(settings.llm_retry_seconds * 2 ** (record.tries - 1))

    async def _ask_once(self, model: ModelSettings, question: Question) -> Answer:
        provider = PROVIDERS[model.provider]
        request = provider.build(model, settings.key_for(model), question)
        try:
            async with asyncio.timeout(settings.llm_timeout_seconds):
                response = await self._http.post(
                    request.url, headers=request.headers, json=request.body
                )
        except (TimeoutError, httpx.TransportError) as error:
            raise LLMError("unavailable") from error
        _check_status(response.status_code)
        try:
            return provider.read(response.content)
        except ValueError as error:
            raise LLMError("unavailable", status=response.status_code) from error

    def _save(self, record: LLMRequest) -> None:
        """Losing a record is better than losing the student's reply, so this never raises."""
        try:
            with Session(self._engine) as session:
                LLMRequestRepository(session).add(record)
                session.commit()
        except SQLAlchemyError:
            log.exception("llm request not recorded")


@asynccontextmanager
async def open_gateway() -> AsyncIterator[LLMGateway]:
    """Open once and share it: it keeps connections to the providers and the database."""
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
    # The gateway sets its own time limit for each try.
    async with httpx.AsyncClient(timeout=None) as http:  # noqa: S113
        try:
            yield LLMGateway(http, engine)
        finally:
            engine.dispose()


def _check_status(status: int) -> None:
    if status in TEMPORARY_STATUSES or status >= 500:
        raise LLMError("unavailable", status=status)
    if status != httpx.codes.OK:
        raise LLMError("rejected", status=status)


def _cost(model: ModelSettings, input_tokens: int, output_tokens: int) -> Decimal:
    total = input_tokens * model.input_price + output_tokens * model.output_price
    return total / 1_000_000


def _log(record: LLMRequest, status: int | None) -> None:
    log.info(
        "llm request",
        job=record.job,
        provider=record.provider,
        model=record.model,
        outcome=record.outcome,
        provider_status=status,
        tries=record.tries,
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        cost_inr=None if record.cost_inr is None else float(record.cost_inr),
        duration_ms=record.duration_ms,
    )
