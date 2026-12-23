"""Sign people in through the real endpoint."""

from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from tests.google import FakeGoogle


def sign_in(client: TestClient, token: str) -> Response:
    response: Response = client.post("/v1/auth/google", json={"id_token": token})
    return response


def as_student(client: TestClient, google: FakeGoogle, **claims: Any) -> dict[str, str]:
    """Sign in and return the headers that prove it."""
    response = sign_in(client, google.token(**claims))
    assert response.status_code == 200, response.text
    return {"authorization": f"Bearer {response.json()['session_token']}"}
