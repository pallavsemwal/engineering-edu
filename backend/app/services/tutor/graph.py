"""How the tutor works on one message, as a LangGraph graph (ADR-0002).

The AI decides what helps next, code does it, and the AI writes about it.
"""

import re
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, aclosing
from typing import Protocol, TypedDict, cast

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from app.llm.gateway import Job, Message, Reply
from app.services.tutor.briefing import ONCE_MORE
from app.services.tutor.choice import SAFE_CHOICE, Choice, read_choice
from app.services.tutor.conversation import NewTurn, NextStep
from app.services.tutor.events import Said, Shown

SENTENCE_END = re.compile(r"[.!?][\"')\]*_$]*\s+|(?<=\S)\s*\n\s*")

STOPPED = "I can't say what the answer is, or whether one is right. Submit yours to find out."
STOPPED_WITH_HINTS = f"{STOPPED} If you're stuck, open the next Hint."


class State(TypedDict, total=False):
    turn: NewTurn
    choice: Choice
    step: NextStep


class Hands(Protocol):
    """Carries out a choice in the database."""

    async def __call__(self, turn: NewTurn, choice: Choice) -> NextStep: ...


class Models(Protocol):
    """The part of the AI gateway that the tutor uses."""

    async def ask(
        self, job: Job, messages: Sequence[Message], *, instructions: str = ""
    ) -> Reply: ...

    def stream(
        self, job: Job, messages: Sequence[Message], *, instructions: str = ""
    ) -> AbstractAsyncContextManager[AsyncIterable[str]]: ...


class TutorGraph:
    def __init__(self, gateway: Models, hands: Hands) -> None:
        self._gateway = gateway
        self._hands = hands
        graph = StateGraph(State)
        graph.add_node("decide", self._decide)
        graph.add_node("act", self._act)
        graph.add_node("write", self._write)
        graph.add_edge(START, "decide")
        graph.add_edge("decide", "act")
        graph.add_edge("act", "write")
        graph.add_edge("write", END)
        self._graph = graph.compile()

    async def reply(self, turn: NewTurn) -> AsyncIterator[Said | Shown]:
        """What was shown, then the checked reply. Raises LLMError, perhaps after some of it."""
        # LangGraph would otherwise send conversations to LangSmith, outside India, if someone
        # sets an environment variable.
        with tracing_context(enabled=False):
            async for event in self._graph.astream({"turn": turn}, stream_mode="custom"):
                yield cast(Said | Shown, event)

    async def _decide(self, state: State) -> State:
        turn = state["turn"]
        for instructions in (turn.instructions, f"{turn.instructions}\n\n{ONCE_MORE}"):
            answer = await self._gateway.ask(
                "tutor_decide", turn.messages, instructions=instructions
            )
            choice = read_choice(answer.text, turn.options)
            if choice is not None:
                return {"choice": choice}
        return {"choice": SAFE_CHOICE}

    async def _act(self, state: State) -> State:
        step = await self._hands(state["turn"], state["choice"])
        if step.shown is not None:
            get_stream_writer()(step.shown)
        return {"step": step}

    async def _write(self, state: State) -> None:
        turn, step, send = state["turn"], state["step"], get_stream_writer()
        before = ""
        async with (
            self._gateway.stream("tutor", turn.messages, instructions=step.instructions) as reply,
            aclosing(_sentences(reply)) as sentences,
        ):
            async for sentence in sentences:
                if step.check and not step.check.allows(sentence, before=before):
                    # What follows would build on it, so stop here.
                    send(Said(STOPPED_WITH_HINTS if step.hints_left else STOPPED))
                    return
                send(Said(sentence))
                before = sentence


async def _sentences(pieces: AsyncIterable[str]) -> AsyncGenerator[str]:
    """Whole sentences with the space after them, so that joining them gives the reply."""
    waiting = ""
    async for piece in pieces:
        waiting += piece
        while end := SENTENCE_END.search(waiting):
            yield waiting[: end.end()]
            waiting = waiting[end.end() :]
    if waiting.strip():
        yield waiting
