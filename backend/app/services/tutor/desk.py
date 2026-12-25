"""Writes replies in the background, so that one is finished even if the student leaves."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from sqlalchemy import Engine
from sqlmodel import Session

from app.core.config import settings
from app.llm.gateway import LLMError, LLMGateway, open_gateway
from app.repositories.attempts import AttemptRepository
from app.repositories.plans import PlanRepository
from app.repositories.tutor import TutorRepository
from app.services.tutor.choice import Choice
from app.services.tutor.conversation import (
    NewTurn,
    NextStep,
    finish_turn,
    record_help,
    take_step,
)
from app.services.tutor.events import Event, Failed, Finished, Said
from app.services.tutor.graph import TutorGraph

UNAVAILABLE = "The tutor can't reply right now. Try again soon, or open a Hint."
NO_REPLY = "The tutor can't reply to that. Try saying it another way, or open a Hint."
INTERRUPTED = "The reply stopped early. Send another message, or open a Hint."

logger = structlog.get_logger(__name__)


class TutorDesk:
    def __init__(self, engine: Engine, gateway: LLMGateway) -> None:
        self._engine = engine
        self._graph = TutorGraph(gateway, self._take_step)
        self._tasks: set[asyncio.Task[None]] = set()

    async def reply(self, turn: NewTurn) -> AsyncIterator[Event]:
        """Leaving early doesn't stop the reply."""
        events: asyncio.Queue[Event] = asyncio.Queue()
        task = asyncio.create_task(self._write(turn, events))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        while True:
            event = await events.get()
            yield event
            if isinstance(event, Finished | Failed):
                return

    async def close(self) -> None:
        """Stop writing. Each turn is saved as failed, so the student can send it again."""
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _write(self, turn: NewTurn, events: asyncio.Queue[Event]) -> None:
        sent = ""
        shown = False
        failed = True
        ending: Event = Failed(UNAVAILABLE)
        try:
            async with asyncio.timeout(settings.tutor_reply_seconds):
                async for event in self._graph.reply(turn):
                    if isinstance(event, Said):
                        if not sent:
                            await asyncio.to_thread(self._record_help, turn)
                        sent += event.text
                    shown = True
                    events.put_nowait(event)
            failed = False
        except LLMError as error:
            ending = Failed(NO_REPLY if error.reason == "no_reply" else UNAVAILABLE)
        except TimeoutError:
            logger.warning("tutor reply took too long")
        except Exception:
            logger.exception("tutor reply crashed")
        finally:
            try:
                finished = await asyncio.shield(
                    asyncio.to_thread(self._finish, turn, sent, failed=failed)
                )
                if not failed:
                    ending = finished
                elif shown:
                    ending = Failed(INTERRUPTED)
            except Exception:
                logger.exception("tutor reply not saved")
                ending = Failed(UNAVAILABLE)
            events.put_nowait(ending)

    async def _take_step(self, turn: NewTurn, choice: Choice) -> NextStep:
        def take() -> NextStep:
            with Session(self._engine) as session:
                return take_step(TutorRepository(session), AttemptRepository(session), turn, choice)

        return await asyncio.to_thread(take)

    def _record_help(self, turn: NewTurn) -> None:
        with Session(self._engine) as session:
            record_help(AttemptRepository(session), turn.attempt_id)

    def _finish(self, turn: NewTurn, reply: str, *, failed: bool) -> Finished:
        with Session(self._engine) as session:
            return finish_turn(
                TutorRepository(session),
                AttemptRepository(session),
                PlanRepository(session),
                turn,
                reply,
                failed=failed,
            )


@asynccontextmanager
async def open_desk(engine: Engine, kind: type[TutorDesk] = TutorDesk) -> AsyncIterator[TutorDesk]:
    async with open_gateway() as gateway:
        desk = kind(engine, gateway)
        try:
            yield desk
        finally:
            await desk.close()
