import asyncio
import uuid
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
from arq import ArqRedis
from arq.worker import Function
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, create_engine

from app.api.student_access import ActiveStudent
from app.core.config import settings
from app.core.email import EmailNotSent, send_email
from app.jobs.__main__ import JOBS
from app.jobs.consent import forget_guardian_addresses
from app.jobs.runner import create_worker, job
from app.main import create_app
from app.services.consent import send_request_email
from tests.databases import connect
from tests.google import FakeGoogle
from tests.inbox import Inbox, open_inbox
from tests.people import Person, birthday, sign_in_person
from tests.query_count import expect_queries

GUARDIAN = "parent@example.com"
SignIn = Callable[..., Person]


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


@pytest.fixture
def family(person: SignIn, inbox: Inbox) -> tuple[Person, Person]:
    """A student under 18 and the Guardian who approved."""
    student, guardian = person("Asha Verma", age=16), person("Meera Verma", age=45)
    assert approve(guardian, link_for(student, inbox)).status_code == 204
    return student, guardian


# From sign-in to approval


def test_a_student_under_18_gets_access_when_their_guardian_approves(
    client: TestClient, person: SignIn, inbox: Inbox
) -> None:
    student = person("Asha Verma")
    assert student.next_step() == "give_date_of_birth"
    student.call("PUT", "/v1/me/date-of-birth", json={"date_of_birth": birthday(16)})
    assert (student.next_step(), status(student)) == ("get_guardian_consent", "not_given")

    address = new_address()
    assert ask(student, f" {address.upper()} ").status_code == 202
    run_queued_jobs()
    assert status(student) == "waiting"
    assert [message["To"] for message in inbox.messages] == [address]
    assert "Asha Verma" in inbox.last_text

    token = inbox.link_token()
    shown = open_link(client, token)
    assert shown.status_code == 200
    assert shown.json()["student_name"] == "Asha Verma"
    assert shown.json()["notice"]["text"]

    guardian = person("Meera Verma", age=45)
    assert approve(guardian, token).status_code == 204

    assert (student.next_step(), status(student)) == (None, "active")


def test_an_adult_student_agrees_for_themselves(person: SignIn) -> None:
    student = person("Ravi", age=18)
    assert student.next_step() == "give_consent"

    body = {"notice_version": notice_version(student)}
    assert student.call("POST", "/v1/consent", json=body).status_code == 204

    assert (student.next_step(), status(student)) == (None, "active")


def test_agreeing_twice_is_recorded_once(person: SignIn, database: str) -> None:
    student = person("Ravi", age=18)
    body = {"notice_version": notice_version(student)}
    for _ in range(2):
        assert student.call("POST", "/v1/consent", json=body).status_code == 204

    with connect(database) as connection:
        rows = connection.execute(
            "SELECT count(*) FROM consent_events WHERE student_id = %s", (student.id,)
        ).fetchall()
    assert rows == [(1,)]


def test_agreeing_to_an_old_notice_is_refused(person: SignIn, inbox: Inbox) -> None:
    """We must be able to prove what was agreed to."""
    adult, student = person("Ravi", age=18), person("Asha", age=16)
    token = link_for(student, inbox)

    old = {"notice_version": "an-older-one"}
    assert adult.call("POST", "/v1/consent", json=old).status_code == 409
    path = "/v1/consent/requests/approve"
    assert adult.call("POST", path, json=old | {"token": token}).status_code == 409

    assert (status(adult), status(student)) == ("not_given", "waiting")


# Who can approve


def test_a_student_under_18_cannot_agree_for_themselves(person: SignIn, inbox: Inbox) -> None:
    student = person("Asha", age=16)
    body = {"notice_version": notice_version(student)}
    assert student.call("POST", "/v1/consent", json=body).status_code == 409

    assert approve(student, link_for(student, inbox)).status_code == 403
    assert status(student) == "waiting"


@pytest.mark.parametrize("age", [None, 17])
def test_a_guardian_must_show_they_are_an_adult(
    person: SignIn, inbox: Inbox, age: int | None
) -> None:
    student = person("Asha", age=16)
    token = link_for(student, inbox)

    assert approve(person("A friend", age=age), token).status_code == 403
    assert status(student) == "waiting"
    assert approve(person("Meera", age=45), token).status_code == 204  # the link still works


# The link


def test_a_link_works_only_once(client: TestClient, person: SignIn, inbox: Inbox) -> None:
    token = link_for(person("Asha", age=16), inbox)
    assert open_link(client, token).status_code == 200
    assert open_link(client, token).status_code == 200  # opening doesn't use it up

    assert approve(person("Meera", age=45), token).status_code == 204

    assert approve(person("Someone", age=45), token).status_code == 404
    assert open_link(client, token).status_code == 404


def test_two_people_approving_at_once_gives_one_guardian(person: SignIn, inbox: Inbox) -> None:
    student = person("Asha", age=16)
    token = link_for(student, inbox)
    adults = [person(f"Adult{number}", age=45) for number in range(4)]

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda adult: approve(adult, token), adults))

    assert codes == [204, 404, 404, 404]
    lists = [adult.call("GET", "/v1/guardian/students").json()["items"] for adult in adults]
    assert sum(len(items) for items in lists) == 1


def test_a_new_request_replaces_the_earlier_link(
    client: TestClient, person: SignIn, inbox: Inbox
) -> None:
    student = person("Asha", age=16)
    first = link_for(student, inbox)
    second = link_for(student, inbox)

    assert open_link(client, first).status_code == 404
    assert open_link(client, second).status_code == 200


def test_a_link_expires(
    client: TestClient, person: SignIn, inbox: Inbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "consent_link_days", 0.00003)  # about 2.6 seconds
    student = person("Asha", age=16)
    token = link_for(student, inbox)
    guardian = person("Meera", age=45)

    asyncio.run(asyncio.sleep(2.7))

    expired, unknown = open_link(client, token), open_link(client, "made-up")
    assert expired.status_code == unknown.status_code == 404
    assert expired.json()["message"] == unknown.json()["message"]
    assert approve(guardian, token).status_code == 404
    assert status(student) == "not_given"


# Asking


@pytest.mark.parametrize(
    "email", ["", "parent", "a@b", "two@example.com,more@example.com", "x@example.com\nBcc: y@z.in"]
)
def test_rejects_an_impossible_address(person: SignIn, email: str) -> None:
    student = person("Asha", age=16)
    body = {"guardian_email": email}
    assert student.call("POST", "/v1/consent/requests", json=body).status_code == 422


def test_a_student_cannot_email_themselves(person: SignIn) -> None:
    student = person("Asha", age=16)
    assert ask(student, student.email.upper()).status_code == 409


@pytest.mark.parametrize("age", [None, 18])
def test_only_students_under_18_ask_a_guardian(person: SignIn, age: int | None) -> None:
    assert ask(person("Ravi", age=age)).status_code == 409


def test_cannot_ask_again_once_approved(family: tuple[Person, Person]) -> None:
    student, _ = family
    assert ask(student).status_code == 409


def test_a_student_can_ask_three_times_a_day(person: SignIn) -> None:
    student = person("Asha", age=16)
    assert [ask(student).status_code for _ in range(4)] == [202, 202, 202, 429]
    assert ask(person("Ravi", age=16)).status_code == 202


def test_one_address_gets_at_most_five_emails_a_day(person: SignIn) -> None:
    """Otherwise many accounts together could use us to send someone spam."""
    address = new_address()
    codes = [ask(person("Asha", age=16), address).status_code for _ in range(6)]
    assert codes == [202] * 5 + [429]


def test_a_name_cannot_carry_a_link_into_the_email(person: SignIn, inbox: Inbox) -> None:
    link_for(person("Win now\nhttps://evil.example/x?y", age=16), inbox)

    assert "evil.example" not in inbox.last_text
    assert "https://evil" not in inbox.last_text


# The email job


def test_running_the_email_job_again_sends_nothing(
    person: SignIn, inbox: Inbox, engine: Engine, database: str
) -> None:
    student = person("Asha", age=16)
    link_for(student, inbox)
    with connect(database) as connection:
        [(request_id,)] = connection.execute(
            "SELECT id FROM consent_requests WHERE student_id = %s", (student.id,)
        ).fetchall()

    send_request_email(engine, request_id)
    send_request_email(engine, uuid.uuid4())  # gone, for example because the account was deleted

    assert len(inbox.messages) == 1


def test_an_email_that_cannot_be_sent_gives_an_error_without_the_address(
    closed_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(settings, "smtp_port", closed_port)

    with pytest.raises(EmailNotSent) as error:
        send_email(GUARDIAN, "Hello", "Hi")

    assert GUARDIAN not in repr(error.value)
    assert error.value.__cause__ is None


@pytest.mark.parametrize("security", ["starttls", "tls"])
def test_never_falls_back_to_sending_without_encryption(
    inbox: Inbox, monkeypatch: pytest.MonkeyPatch, security: str
) -> None:
    """The stand-in has no encryption, so sending must fail."""
    monkeypatch.setattr(settings, "smtp_security", security)
    monkeypatch.setattr("app.core.email.TIMEOUT_SECONDS", 1)

    with pytest.raises(EmailNotSent):
        send_email(GUARDIAN, "Hello", "Hi")
    assert inbox.messages == []


def test_guardian_addresses_are_forgotten(
    person: SignIn,
    inbox: Inbox,
    database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """We keep an address only while its link works."""
    approved, replaced, expired = (person(name, age=16) for name in ("A", "B", "C"))
    approve(person("Meera", age=45), link_for(approved, inbox))
    ask(replaced)
    ask(replaced)
    monkeypatch.setattr(settings, "consent_link_days", 0)
    ask(expired)

    async def queue_clean_up() -> None:
        async with ArqRedis.from_url(settings.redis_url) as redis:
            await redis.enqueue_job("forget_guardian_addresses", _queue_name=settings.job_queue)

    monkeypatch.setattr(settings, "job_queue", f"test:{uuid.uuid4().hex}")  # leave the emails
    asyncio.run(queue_clean_up())
    run_queued_jobs([job(forget_guardian_addresses)])

    def addresses(student: Person) -> list[bool]:
        with connect(database) as connection:
            rows = connection.execute(
                "SELECT guardian_email IS NOT NULL FROM consent_requests"
                " WHERE student_id = %s ORDER BY created_at",
                (student.id,),
            ).fetchall()
        return [row[0] for row in rows]

    assert addresses(approved) == [False]
    assert addresses(replaced) == [False, True]
    assert addresses(expired) == [False]


# Guardians


def test_a_guardian_sees_only_their_own_students(
    person: SignIn, inbox: Inbox, family: tuple[Person, Person]
) -> None:
    asha, meera = family
    ravi = person("Ravi Verma", age=15)
    approve(meera, link_for(ravi, inbox))
    other = person("Someone else", age=45)

    first = meera.call("GET", "/v1/guardian/students", params={"limit": 1}).json()
    second = meera.call(
        "GET", "/v1/guardian/students", params={"limit": 1, "after": first["next"]}
    ).json()

    assert second["next"] is None
    students = first["items"] + second["items"]
    assert sorted(students, key=lambda item: item["name"]) == [
        {"id": asha.id, "name": "Asha Verma", "consent": "active"},
        {"id": ravi.id, "name": "Ravi Verma", "consent": "active"},
    ]
    assert other.call("GET", "/v1/guardian/students").json()["items"] == []


def test_listing_more_students_takes_no_more_queries(
    person: SignIn, inbox: Inbox, family: tuple[Person, Person]
) -> None:
    _, guardian = family
    for name in ("B", "C"):
        approve(guardian, link_for(person(name, age=15), inbox))

    with expect_queries(3):  # the session, the students, their consent
        assert len(guardian.call("GET", "/v1/guardian/students").json()["items"]) == 3


def test_withdrawing_stops_access_at_once_and_is_final(family: tuple[Person, Person]) -> None:
    student, guardian = family

    assert withdraw(guardian, student).status_code == 204
    assert withdraw(guardian, student).status_code == 204  # safe to repeat

    assert (student.next_step(), status(student)) == ("consent_withdrawn", "withdrawn")
    assert ask(student).status_code == 409
    [shown] = guardian.call("GET", "/v1/guardian/students").json()["items"]
    assert shown["consent"] == "withdrawn"


def test_only_the_students_own_guardian_can_withdraw(
    person: SignIn, family: tuple[Person, Person]
) -> None:
    student, _ = family
    assert withdraw(person("Someone else", age=45), student).status_code == 404
    assert withdraw(student, student).status_code == 404
    assert status(student) == "active"


def test_turning_18_ends_the_guardians_access(family: tuple[Person, Person], database: str) -> None:
    student, guardian = family
    with connect(database) as connection:  # nobody can change their own date of birth
        connection.execute(
            "UPDATE accounts SET date_of_birth = %s WHERE id = %s", (birthday(18), student.id)
        )

    assert student.next_step() == "give_consent"
    assert guardian.call("GET", "/v1/guardian/students").json()["items"] == []
    assert withdraw(guardian, student).status_code == 404

    body = {"notice_version": notice_version(student)}
    student.call("POST", "/v1/consent", json=body)
    assert student.next_step() is None


def test_turning_18_does_not_undo_a_withdrawal(
    family: tuple[Person, Person], database: str
) -> None:
    student, guardian = family
    withdraw(guardian, student)
    with connect(database) as connection:
        connection.execute(
            "UPDATE accounts SET date_of_birth = %s WHERE id = %s", (birthday(18), student.id)
        )

    body = {"notice_version": notice_version(student)}
    assert student.call("POST", "/v1/consent", json=body).status_code == 409
    assert student.next_step() == "consent_withdrawn"


# The logbook


def test_the_logbook_records_each_step_and_cannot_be_changed(
    family: tuple[Person, Person], database: str
) -> None:
    student, guardian = family
    version = notice_version(student)
    withdraw(guardian, student)
    withdraw(guardian, student)

    with connect(database) as connection:
        rows = connection.execute(
            "SELECT action, actor_id::text, notice_version FROM consent_events"
            " WHERE student_id = %s ORDER BY id",
            (student.id,),
        ).fetchall()
        assert rows == [("approved", guardian.id, version), ("withdrawn", guardian.id, version)]
        for change in (
            "UPDATE consent_events SET action = 'approved'",
            "DELETE FROM consent_events",
            "TRUNCATE consent_events",
        ):
            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(change)


# The shared check

# These must work before consent. Anything else that isn't for staff goes under /v1/student.
WORKS_WITHOUT_CONSENT = {
    "/health",
    "/health/ready",
    "/v1/auth/google",
    "/v1/auth/sign-out",
    "/v1/me",
    "/v1/me/date-of-birth",
    "/v1/consent",
    "/v1/consent/requests",
    "/v1/consent/requests/open",
    "/v1/consent/requests/approve",
    "/v1/guardian/students",
    "/v1/guardian/students/{student_id}/consent",
}


def test_every_endpoint_needs_consent_unless_it_is_listed_here(person: SignIn) -> None:
    """Finds endpoints itself, so a new one can't be added without the check."""
    student = person("Asha", age=16)
    paths = create_app().openapi()["paths"]
    assert paths.keys() >= WORKS_WITHOUT_CONSENT

    for path, methods in paths.items():
        if path in WORKS_WITHOUT_CONSENT or path.startswith("/v1/staff"):
            continue
        assert path.startswith("/v1/student/"), f"{path} has no consent check"
        for method in methods:
            assert student.call(method.upper(), path).status_code == 403, path


def test_the_shared_check_follows_consent(client: TestClient, person: SignIn, inbox: Inbox) -> None:
    def personal(student: ActiveStudent) -> str:
        return student.name

    app: Any = client.app
    app.add_api_route("/v1/student/test", personal)

    def works(someone: Person) -> int:
        return someone.call("GET", "/v1/student/test").status_code

    assert client.get("/v1/student/test").status_code == 401
    student, guardian = person("Asha", age=16), person("Meera", age=45)
    assert works(person("New")) == 403
    assert works(student) == 403
    token = link_for(student, inbox)
    assert works(student) == 403
    approve(guardian, token)
    assert works(student) == 200
    withdraw(guardian, student)
    assert works(student) == 403
