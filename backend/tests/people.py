"""Signed-in people for tests."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from httpx2 import Response

from tests.google import FakeGoogle
from tests.signing_in import as_student


def birthday(age: int, *, days: int = 0) -> str:
    """The date of birth of someone who turned `age` today in India, or `days` later."""
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=days)
    try:
        return day.replace(year=day.year - age).isoformat()
    except ValueError:  # 29 February in a year without one
        return date(day.year - age, 3, 1).isoformat()


@dataclass
class Person:
    client: TestClient
    headers: dict[str, str]
    id: str
    email: str

    def call(self, method: str, path: str, **options: Any) -> Response:
        response: Response = self.client.request(method, path, headers=self.headers, **options)
        return response

    def next_step(self) -> str | None:
        step: str | None = self.call("GET", "/v1/me").json()["next_step"]
        return step


SignIn = Callable[..., Person]


def sign_in_person(
    client: TestClient, google: FakeGoogle, name: str, *, age: int | None = None, **claims: Any
) -> Person:
    email = claims.pop("email", f"{name.split()[0].lower()}@example.com")
    headers = as_student(client, google, name=name, email=email, **claims)
    person = Person(client, headers, client.get("/v1/me", headers=headers).json()["id"], email)
    if age is not None:
        body = {"date_of_birth": birthday(age)}
        assert person.call("PUT", "/v1/me/date-of-birth", json=body).status_code == 200
    return person
