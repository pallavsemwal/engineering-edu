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
KEY = "test-key-123"


@dataclass
class FakeProvider:
    """Answers each request with the next planned response, then keeps repeating the last one."""

    name: Provider
    base_url: str = ""
    plan: list[tuple[int, dict[str, Any], float]] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)

    def will_reply(self, text: str, *, cut_short: bool = False) -> None:
        self.plan.append((200, self._reply(text, cut_short), 0))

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
            status, answer, delay = step
            time.sleep(delay)
            try:
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(answer).encode())
            except OSError:  # the caller gave up waiting
                pass

        def log_message(self, *_: object) -> None: ...

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        provider.base_url = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield provider
        server.shutdown()
