"""Asking for, giving and withdrawing consent through the real endpoints."""

import asyncio
import uuid
from collections.abc import Sequence

from arq.worker import Function
from fastapi.testclient import TestClient
from httpx2 import Response

from app.jobs.__main__ import JOBS
from app.jobs.runner import create_worker
from tests.inbox import Inbox
from tests.people import Person


def run_queued_jobs(jobs: Sequence[Function] = JOBS) -> None:
    async def run() -> None:
        worker = create_worker(jobs, burst=True)
        await worker.async_run()
        await worker.close()

    asyncio.run(run())


def new_address() -> str:
    """Each address can get only 5 emails a day, so tests don't share one."""
    return f"{uuid.uuid4().hex}@example.com"


def ask(student: Person, email: str | None = None) -> Response:
    body = {"guardian_email": email or new_address()}
    return student.call("POST", "/v1/consent/requests", json=body)


def notice_version(person: Person) -> str:
    version: str = person.call("GET", "/v1/consent").json()["notice"]["version"]
    return version


def status(person: Person) -> str:
    value: str = person.call("GET", "/v1/consent").json()["status"]
    return value


def open_link(client: TestClient, token: str) -> Response:
    response: Response = client.post("/v1/consent/requests/open", json={"token": token})
    return response


def approve(guardian: Person, token: str) -> Response:
    body = {"token": token, "notice_version": notice_version(guardian)}
    return guardian.call("POST", "/v1/consent/requests/approve", json=body)


def withdraw(guardian: Person, student: Person) -> Response:
    return guardian.call("DELETE", f"/v1/guardian/students/{student.id}/consent")


def link_for(student: Person, inbox: Inbox) -> str:
    assert ask(student).status_code == 202
    run_queued_jobs()
    return inbox.link_token()
