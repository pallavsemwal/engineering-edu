"""Stand-ins for AI providers: real HTTP servers that answer in each provider's documented format.

Gemini: https://ai.google.dev/api/generate-content
OpenAI: https://platform.openai.com/docs/api-reference/chat
"""

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Literal

Provider = Literal["gemini", "openai"]
Ending = Literal["complete", "cut_short", "refused", "broken_off", "error"]
KEY = "test-key-123"


@dataclass
class Stream:
    """A reply sent bit by bit, as server-sent events."""

    events: list[dict[str, Any] | str]
    pause: float  # before the last event, to look like a provider that stalls
    left_early: threading.Event = field(default_factory=threading.Event)


@dataclass
class FakeProvider:
    """Answers each request with the next planned response, then keeps repeating the last one."""

    name: Provider
    base_url: str = ""
    plan: list[tuple[int, dict[str, Any], float] | Stream] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)

    def will_reply(self, text: str, *, cut_short: bool = False, after: float = 0) -> None:
        self.plan.append((200, self._reply(text, cut_short), after))

    def will_refuse(self) -> None:
        """The provider's safety filter blocks the conversation."""
        bodies: dict[Provider, dict[str, Any]] = {
            "gemini": {
                "promptFeedback": {"blockReason": "SAFETY"},
                "usageMetadata": {"promptTokenCount": 12},
            },
            "openai": {
                "choices": [{"message": {"content": None}, "finish_reason": "content_filter"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 0},
            },
        }
        self.plan.append((200, bodies[self.name], 0))

    def will_fail(self, status: int) -> None:
        self.plan.append((status, {"error": {"message": "provider detail"}}, 0))

    def will_hang(self, seconds: float) -> None:
        self.plan.append((200, self._reply("too late", False), seconds))

    def will_stream(
        self,
        *pieces: str,
        ending: Ending = "complete",
        reports_usage: bool = True,
        pause: float = 0,
    ) -> Stream:
        """Send the pieces one by one. Uses 12 tokens in and 30 out, like the other replies."""
        build = self._gemini_events if self.name == "gemini" else self._openai_events
        events = build(pieces, ending, reports_usage)
        if ending == "error":  # some services report a failure inside a stream that began well
            events.append({"error": {"message": "provider detail"}})
        stream = Stream(events, pause)
        self.plan.append(stream)
        return stream

    def _gemini_events(
        self, pieces: tuple[str, ...], ending: Ending, reports_usage: bool
    ) -> list[dict[str, Any] | str]:
        """Thinking comes first. The token counts grow, and the last event has the totals."""
        thought = {"parts": [{"text": "private thinking", "thought": True}]}
        events: list[dict[str, Any] | str] = [{"candidates": [{"content": thought}]}]
        for piece in pieces:
            events.append({"candidates": [{"content": {"parts": [{"text": piece}]}}]})
        if reports_usage:
            for event in events:
                assert isinstance(event, dict)
                event["usageMetadata"] = {"promptTokenCount": 12, "thoughtsTokenCount": 20}
        reasons = {"complete": "STOP", "cut_short": "MAX_TOKENS", "refused": "SAFETY"}
        if ending in reasons:
            last: dict[str, Any] = {"candidates": [{"finishReason": reasons[ending]}]}
            if reports_usage:
                last["usageMetadata"] = {
                    "promptTokenCount": 12,
                    "candidatesTokenCount": 10,
                    "thoughtsTokenCount": 20,
                }
            events.append(last)
        return events

    def _openai_events(
        self, pieces: tuple[str, ...], ending: Ending, reports_usage: bool
    ) -> list[dict[str, Any] | str]:
        """Usage has its own event with no choices, after the reply and before [DONE]."""
        deltas: list[dict[str, Any]] = [{"role": "assistant", "content": ""}]
        deltas += [{"content": piece} for piece in pieces]
        events: list[dict[str, Any] | str] = [
            {"choices": [{"delta": delta, "finish_reason": None}], "usage": None}
            for delta in deltas
        ]
        reasons = {"complete": "stop", "cut_short": "length", "refused": "content_filter"}
        if ending in reasons:
            events.append({"choices": [{"delta": {}, "finish_reason": reasons[ending]}]})
            if reports_usage:
                usage = {"prompt_tokens": 12, "completion_tokens": 30}
                events.append({"choices": [], "usage": usage})
            events.append("[DONE]")
        return events

    def _reply(self, text: str, cut_short: bool) -> dict[str, Any]:
        """12 tokens in and 30 out. Gemini reports thinking separately but charges for it."""
        if self.name == "gemini":
            return {
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": "private thinking", "thought": True}]
                            + [{"text": part} for part in (text[:4], text[4:])],
                        },
                        "finishReason": "MAX_TOKENS" if cut_short else "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 12,
                    "candidatesTokenCount": 10,
                    "thoughtsTokenCount": 20,
                },
            }
        return {
            "choices": [
                {
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "length" if cut_short else "stop",
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 30},
        }


def _halves(data: bytes) -> tuple[bytes, bytes]:
    """Networks split data anywhere, even inside one character."""
    middle = next((i for i, byte in enumerate(data) if byte > 127), len(data) // 2) + 1
    return data[:middle], data[middle:]


@contextmanager
def fake_provider(name: Provider) -> Iterator[FakeProvider]:
    provider = FakeProvider(name)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            provider.requests.append(
                {"path": self.path, "headers": dict(self.headers.items()), "body": body}
            )
            step = provider.plan.pop(0) if len(provider.plan) > 1 else provider.plan[0]
            if isinstance(step, Stream):
                self._send_stream(step)
                return
            status, answer, delay = step
            time.sleep(delay)
            try:
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(answer).encode())
            except OSError:  # the caller gave up waiting
                pass

        def _send_stream(self, stream: Stream) -> None:
            self.send_response(200)
            self.send_header("content-type", "text/event-stream; charset=utf-8")
            self.end_headers()
            try:
                self.wfile.write(b": keep-alive\n\n")  # services may send comments like this
                for number, event in enumerate(stream.events, start=1):
                    if number == len(stream.events):
                        time.sleep(stream.pause)
                    text = (
                        event if isinstance(event, str) else json.dumps(event, ensure_ascii=False)
                    )
                    for part in _halves(f"data: {text}\n\n".encode()):
                        self.wfile.write(part)
                        time.sleep(0.005)  # so that the halves arrive separately
            except OSError:
                stream.left_early.set()

        def log_message(self, *_: object) -> None: ...

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        provider.base_url = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield provider
        server.shutdown()
