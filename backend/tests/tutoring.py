"""Talking to the tutor, with a stand-in AI behind it."""

import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from tests.ai_providers import FakeProvider
from tests.people import Person


@dataclass
class Heard:
    """What the student's app received."""

    status: int
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    # When the request was refused.
    message: str = ""
    code: str = ""
    retry_after: int = 0

    @property
    def text(self) -> str:
        return "".join(data["text"] for name, data in self.events if name == "text")

    @property
    def ending(self) -> str:
        return self.events[-1][0]

    @property
    def last(self) -> dict[str, Any]:
        return self.events[-1][1]


def read_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Server-sent events: https://html.spec.whatwg.org/multipage/server-sent-events.html"""
    events = []
    for block in body.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


def say(student: Person, attempt: str, text: str, request_id: str | None = None) -> Heard:
    body = {"request_id": request_id or str(uuid.uuid4()), "text": text}
    response = student.call("POST", f"{attempt}/tutor/messages", json=body)
    if response.status_code != 200:
        refusal = response.json()
        wait = int(response.headers.get("Retry-After", 0))
        return Heard(response.status_code, [], refusal["message"], refusal["code"], wait)
    return Heard(200, read_events(response.text))


def conversation(student: Person, attempt: str, **params: Any) -> dict[str, Any]:
    response = student.call("GET", f"{attempt}/tutor/messages", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def turns(student: Person, attempt: str) -> list[dict[str, Any]]:
    """Newest first."""
    items: list[dict[str, Any]] = conversation(student, attempt)["items"]
    return items


def sent_to(ai: FakeProvider) -> str:
    """Everything in the latest request, as text."""
    return json.dumps(ai.requests[-1]["body"], ensure_ascii=False)


def messages_to(ai: FakeProvider) -> list[tuple[str, str]]:
    """The conversation in the latest request, without the instructions."""
    messages = ai.requests[-1]["body"]["messages"]
    return [(each["role"], each["content"]) for each in messages if each["role"] != "system"]


ACTIONS = {"ask", "explain", "unlock_hint", "suggest_retry", "offer_fresh_problem"}


def will_choose(chooser: FakeProvider, action: str, **details: str) -> None:
    """The AI that decides picks this next."""
    chooser.will_reply(json.dumps({"action": action, **details}))


def allowed(chooser: FakeProvider) -> set[str]:
    """The actions that the AI could pick from in the latest request."""
    return {action for action in ACTIONS if f'"{action}"' in instructions_to(chooser)}


def instructions_to(ai: FakeProvider) -> str:
    text: str = ai.requests[-1]["body"]["messages"][0]["content"]
    return text
