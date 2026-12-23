"""How the tutor works on one message, as a LangGraph graph (ADR-0002).

It has one step so far: write the reply. Choosing the next teaching step comes with ticket #31.
"""

import re
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator
from contextlib import aclosing
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from app.llm.gateway import LLMGateway
from app.services.tutor.conversation import NewTurn

SENTENCE_END = re.compile(r"[.!?][\"')\]*_$]*\s+|(?<=\S)\s*\n\s*")

STOPPED = "I can't say what the answer is, or whether one is right. Submit yours to find out."
STOPPED_WITH_HINTS = f"{STOPPED} If you're stuck, open the next Hint."


class State(TypedDict):
    turn: NewTurn


class TutorGraph:
    def __init__(self, gateway: LLMGateway) -> None:
        self._gateway = gateway
        graph = StateGraph(State)
        graph.add_node("write", self._write)
        graph.add_edge(START, "write")
        graph.add_edge("write", END)
        self._graph = graph.compile()

    async def reply(self, turn: NewTurn) -> AsyncIterator[str]:
        """The checked reply, sentence by sentence. Raises LLMError, perhaps after some text."""
        # LangGraph would otherwise send conversations to LangSmith, outside India, if someone
        # sets an environment variable.
        with tracing_context(enabled=False):
            async for sentence in self._graph.astream({"turn": turn}, stream_mode="custom"):
                yield str(sentence)

    async def _write(self, state: State) -> None:
        turn, send = state["turn"], get_stream_writer()
        before = ""
        async with (
            self._gateway.stream("tutor", turn.messages, instructions=turn.instructions) as reply,
            aclosing(_sentences(reply)) as sentences,
        ):
            async for sentence in sentences:
                if turn.check and not turn.check.allows(sentence, before=before):
                    # What follows would build on it, so stop here.
                    send(STOPPED_WITH_HINTS if turn.hints_left else STOPPED)
                    return
                send(sentence)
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
