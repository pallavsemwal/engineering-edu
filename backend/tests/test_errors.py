"""Every error has one shape, and never shows what went wrong inside."""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.logs import configure_logs
from app.main import create_app

EMAIL = "asha@example.com"


class Answer(BaseModel):
    value: int


@pytest.fixture
def app() -> FastAPI:
    """The real app, plus test-only routes that fail in different ways."""
    app = create_app()

    @app.get("/test/crash")
    def crash() -> None:
        raise RuntimeError(f"no such student: {EMAIL}")

    @app.post("/test/answers")
    def answer(body: Answer) -> None: ...

    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def test_unknown_page(client: TestClient) -> None:
    response = client.get("/nope")

    assert response.status_code == 404
    assert response.json() == {
        "code": "not_found",
        "message": "Not Found",
        "request_id": response.headers["x-request-id"],
    }


def test_wrong_method_keeps_the_allow_header(client: TestClient) -> None:
    response = client.post("/health")

    assert response.status_code == 405
    assert response.json()["code"] == "method_not_allowed"
    assert response.headers["allow"] == "GET"


def test_invalid_input_names_the_field_but_does_not_repeat_the_value(client: TestClient) -> None:
    response = client.post("/test/answers", json={"value": EMAIL})

    assert response.status_code == 422
    assert set(response.json()) == {"code", "message", "request_id"}
    assert response.json()["code"] == "invalid_request"
    assert "body.value" in response.json()["message"]
    assert EMAIL not in response.text


def test_crash_returns_the_standard_error_without_details(client: TestClient) -> None:
    response = client.get("/test/crash")

    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "message": "Something went wrong. Please try again.",
        "request_id": response.headers["x-request-id"],
    }


def test_crash_is_logged_with_where_it_happened_but_not_its_message(
    capsys: pytest.CaptureFixture[str], client: TestClient
) -> None:
    configure_logs()  # again, so that logs go to the output captured for this test
    response = client.get("/test/crash")

    logs = capsys.readouterr().out
    crashes = [line for line in map(json.loads, logs.splitlines()) if line["level"] == "error"]
    assert len(crashes) == 1
    assert crashes[0]["request_id"] == response.headers["x-request-id"]
    assert crashes[0]["exception"]["type"] == "RuntimeError"
    assert any("in crash" in frame for frame in crashes[0]["exception"]["stack"])
    assert EMAIL not in logs


def test_each_request_gets_its_own_id(client: TestClient) -> None:
    first = client.get("/health", headers={"x-request-id": "chosen-by-the-caller"})
    second = client.get("/health")

    assert first.headers["x-request-id"] != second.headers["x-request-id"]
    assert first.headers["x-request-id"] != "chosen-by-the-caller"
