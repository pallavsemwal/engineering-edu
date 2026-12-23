"""Writes replies in the background, so that one is finished even if the student leaves."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import structlog
from sqlalchemy import Engine
from sqlmodel import Session

from app.core.config import settings
from app.llm.gateway import LLMError, open_gateway
from app.repositories.attempts import AttemptRepository
from app.repositories.tutor import TutorRepository
from app.services.tutor.conversation import NewTurn, finish_turn, record_help
from app.services.tutor.graph import TutorGraph

UNAVAILABLE = "The tutor can't reply right now. Try again soon, or open a Hint."
NO_REPLY = "The tutor can't reply to that. Try saying it another way, or open a Hint."
INTERRUPTED = "The reply stopped early. Send another message, or open a Hint."

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Said:
    text: str


@dataclass(frozen=True)
class Finished:
    assisted: bool


@dataclass(frozen=True)
class Failed:
    message: str


Event = Said | Finished | Failed


class TutorDesk:
    def __init__(self, engine: Engine, graph: TutorGraph) -> None:
        self._engine = engine
        self._graph = graph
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
            if not isinstance(event, Said):
                return

    async def close(self) -> None:
        """Stop writing. Each turn is saved as failed, so the student can send it again."""
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _write(self, turn: NewTurn, events: asyncio.Queue[Event]) -> None:
        sent = ""
        ending: Event = Failed(UNAVAILABLE)
        try:
            async with asyncio.timeout(settings.tutor_reply_seconds):
                async for sentence in self._graph.reply(turn):
                    if not sent:
                        await asyncio.to_thread(self._record_help, turn)
                    sent += sentence
                    events.put_nowait(Said(sentence))
            ending = Finished(assisted=False)
        except LLMError as error:
            ending = Failed(NO_REPLY if error.reason == "no_reply" else UNAVAILABLE)
        except TimeoutError:
            logger.warning("tutor reply took too long")
        except Exception:
            logger.exception("tutor reply crashed")
        finally:
            failed = isinstance(ending, Failed)
            try:
                assisted = await asyncio.shield(
                    asyncio.to_thread(self._finish, turn, sent, failed=failed)
                )
                if not failed:
                    ending = Finished(assisted)
                elif sent:
                    ending = Failed(INTERRUPTED)
            except Exception:
                logger.exception("tutor reply not saved")
                ending = Failed(UNAVAILABLE)
            events.put_nowait(ending)

    def _record_help(self, turn: NewTurn) -> None:
        with Session(self._engine) as session:
            record_help(AttemptRepository(session), turn.attempt_id)

    def _finish(self, turn: NewTurn, reply: str, *, failed: bool) -> bool:
        with Session(self._engine) as session:
            return finish_turn(
                TutorRepository(session), AttemptRepository(session), turn, reply, failed=failed
            )


@asynccontextmanager
async def open_desk(engine: Engine) -> AsyncIterator[TutorDesk]:
    async with open_gateway() as gateway:
        desk = TutorDesk(engine, TutorGraph(gateway))
        try:
            yield desk
        finally:
            await desk.close()
