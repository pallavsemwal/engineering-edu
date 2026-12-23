"""Shared fixtures. Tests use the real Postgres and Redis from infra/docker-compose.yml."""

import socket
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine

from app.core.config import LLM_JOBS, ModelSettings, settings
from app.main import create_app
from tests.consenting import approve, link_for
from tests.databases import migrated_database
from tests.google import CLIENT_ID, FakeGoogle, fake_google
from tests.inbox import Inbox, open_inbox
from tests.people import Person, SignIn, sign_in_person

StartApp = Callable[..., TestClient]


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never call a real model from a test, even if backend/.env sets one up."""
    for job in LLM_JOBS:
        monkeypatch.setattr(settings, f"llm_{job}", ModelSettings())


@pytest.fixture(autouse=True)
def own_job_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep test jobs away from a worker that is running on this machine."""
    monkeypatch.setattr(settings, "job_queue", f"test:{uuid.uuid4().hex}")


@pytest.fixture(autouse=True)
def own_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests use different databases, so they must not share answers."""
    monkeypatch.setattr(settings, "cache_prefix", f"test:{uuid.uuid4().hex}")


@pytest.fixture
def start_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[StartApp]:
    """Start the app, optionally pointed at different services, and stop it after the test."""
    clients: list[TestClient] = []

    def start(*, database_url: str | None = None, redis_url: str | None = None) -> TestClient:
        if database_url is not None:
            monkeypatch.setattr(settings, "database_url", database_url)
        if redis_url is not None:
            monkeypatch.setattr(settings, "redis_url", redis_url)
        # A new address each time, so rate limits never carry over between tests.
        client = TestClient(create_app(), client=(f"test-{uuid.uuid4().hex}", 1))
        client.__enter__()
        clients.append(client)
        return client

    yield start
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def closed_port() -> int:
    """A local port where nothing is listening, so connecting to it really fails."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


@pytest.fixture
def silent_port() -> Iterator[int]:
    """A local port that accepts connections but never replies, like a hung service."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        yield sock.getsockname()[1]


@pytest.fixture(scope="session")
def database() -> Iterator[str]:
    """One migrated database for the whole run. Tests use new accounts, so they don't clash."""
    with migrated_database() as url:
        yield url


@pytest.fixture(scope="session")
def google() -> Iterator[FakeGoogle]:
    with fake_google() as google:
        yield google


@pytest.fixture
def client(
    start_app: StartApp, database: str, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """The app with a migrated database and Google sign-in."""
    monkeypatch.setattr(settings, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "google_keys_url", google.keys_url)
    return start_app(database_url=database)


@pytest.fixture
def inbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[Inbox]:
    with open_inbox() as inbox:
        monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
        monkeypatch.setattr(settings, "smtp_port", inbox.port)
        yield inbox


@pytest.fixture
def person(client: TestClient, google: FakeGoogle) -> SignIn:
    def person(name: str, **options: Any) -> Person:
        return sign_in_person(client, google, name, **options)

    return person


@pytest.fixture
def engine(database: str) -> Iterator[Engine]:
    engine = create_engine(database)
    yield engine
    engine.dispose()


@pytest.fixture
def family(person: SignIn, inbox: Inbox) -> tuple[Person, Person]:
    """A student under 18 and the Guardian who approved."""
    student, guardian = person("Asha Verma", age=16), person("Meera Verma", age=45)
    assert approve(guardian, link_for(student, inbox)).status_code == 204
    return student, guardian
