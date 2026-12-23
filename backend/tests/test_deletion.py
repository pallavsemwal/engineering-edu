"""Deleting accounts, through the API and the real background job."""

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from arq import ArqRedis
from fastapi.testclient import TestClient
from httpx2 import Response
from psycopg import sql
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel

from app.core.config import Settings, settings
from app.jobs.__main__ import JOBS, SCHEDULED
from app.jobs.deletion import delete_accounts
from app.jobs.runner import job
from app.models.attempts import Attempt, AttemptAnswer, Result, SessionEvent
from app.models.content import (
    Chapter,
    Concept,
    ContentSet,
    Problem,
    ProblemVersion,
    Subject,
    Unit,
)
from app.models.staff import Role
from app.models.tutor import TutorConversation, TutorTurn
from app.repositories.plans import PlanRepository
from app.repositories.staff import StaffRepository
from app.services.accounts import today_in_india
from app.services.deletion import DELETED, KEPT, DeletionFailed, delete_due_accounts
from app.services.plans import grant_premium
from app.services.staff import AccountNotFound, give_role
from tests.consenting import (
    approve,
    ask,
    link_for,
    notice_version,
    open_link,
    run_queued_jobs,
    status,
    withdraw,
)
from tests.databases import connect
from tests.google import FakeGoogle
from tests.inbox import Inbox
from tests.people import Person, SignIn
from tests.signing_in import sign_in


def delete(person: Person) -> Response:
    return person.call("DELETE", "/v1/me")


def exists(person: Person, database: str) -> bool:
    with connect(database) as connection:
        rows = connection.execute("SELECT 1 FROM accounts WHERE id = %s", (person.id,)).fetchall()
    return bool(rows)


def days_pass(person: Person, database: str, days: float) -> None:
    """Move the request into the past, as if this many days had gone by."""
    with connect(database) as connection:
        connection.execute(
            "UPDATE accounts SET deletion_requested_at ="
            " deletion_requested_at - make_interval(secs => %s) WHERE id = %s",
            (days * 86_400, person.id),
        )


def tables_mentioning(database: str, text: str) -> set[str]:
    """Every table in the database that holds this text in any column."""
    found = set()
    with connect(database) as connection:
        tables = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
        for (table,) in tables:
            query = sql.SQL("SELECT 1 FROM {table} WHERE strpos({table}::text, %s) > 0 LIMIT 1")
            if connection.execute(query.format(table=sql.Identifier(table)), (text,)).fetchall():
                found.add(table)
    return found


# Access stops at once


def test_deleting_an_account_signs_out_every_device(
    client: TestClient, google: FakeGoogle, person: SignIn
) -> None:
    google_id = uuid.uuid4().hex
    phone, laptop = person("Ravi", age=18, sub=google_id), person("Ravi", sub=google_id)
    assert phone.id == laptop.id

    assert delete(phone).status_code == 204

    assert phone.call("GET", "/v1/me").status_code == 401
    assert laptop.call("GET", "/v1/me").status_code == 401


def test_cannot_sign_in_while_the_account_is_being_deleted(
    client: TestClient, google: FakeGoogle, person: SignIn, database: str
) -> None:
    google_id = uuid.uuid4().hex
    delete(person("Ravi", sub=google_id))

    refused = sign_in(client, google.token(sub=google_id, name="New Name"))

    assert refused.status_code == 403
    assert "being deleted" in refused.json()["message"]
    assert tables_mentioning(database, "New Name") == set()  # nothing new is saved either


def test_can_start_again_with_a_new_account_once_deleted(
    person: SignIn, engine: Engine, database: str
) -> None:
    google_id = uuid.uuid4().hex
    old = person("Ravi", age=18, sub=google_id)
    delete(old)
    days_pass(old, database, 7)
    delete_due_accounts(engine)

    new = person("Ravi", sub=google_id)

    assert new.id != old.id
    assert new.next_step() == "give_date_of_birth"


def test_signing_in_at_the_same_moment_leaves_no_way_in(
    client: TestClient, google: FakeGoogle, person: SignIn
) -> None:
    for _ in range(5):
        google_id = uuid.uuid4().hex
        student = person("Ravi", sub=google_id)
        token = google.token(sub=google_id)
        with ThreadPoolExecutor(2) as pool:
            signing_in = pool.submit(sign_in, client, token)
            assert pool.submit(delete, student).result().status_code == 204
        if signing_in.result().status_code == 200:
            headers = {"authorization": f"Bearer {signing_in.result().json()['session_token']}"}
            assert client.get("/v1/me", headers=headers).status_code == 401


def test_deleting_stops_the_link_sent_to_a_guardian(
    client: TestClient, person: SignIn, inbox: Inbox, database: str
) -> None:
    student, guardian = person("Asha", age=16), person("Meera", age=45)
    address = f"{uuid.uuid4().hex}@example.com"
    ask(student, address)
    run_queued_jobs()
    token = inbox.link_token()

    delete(student)

    assert open_link(client, token).status_code == 404
    assert approve(guardian, token).status_code == 404
    assert tables_mentioning(database, address) == set()


# When the data goes


def test_deleted_by_the_scheduled_job_within_7_days(person: SignIn, database: str) -> None:
    student, other = person("Ravi", age=18), person("Someone else", age=18)
    delete(student)

    async def queue_job() -> None:
        async with ArqRedis.from_url(settings.redis_url) as redis:
            await redis.enqueue_job("delete_accounts", _queue_name=settings.job_queue)

    def run_job() -> None:
        asyncio.run(queue_job())
        run_queued_jobs([*JOBS, job(delete_accounts)])

    days_pass(student, database, 5.9)
    run_job()
    assert exists(student, database)

    days_pass(student, database, 0.2)
    run_job()
    assert not exists(student, database)
    assert exists(other, database)
    assert "delete_accounts" in {scheduled.name for scheduled in SCHEDULED}


def test_the_wait_is_a_setting(
    person: SignIn, engine: Engine, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = person("Ravi", age=18)
    delete(student)

    monkeypatch.setattr(settings, "deletion_wait_days", 0)
    delete_due_accounts(engine)

    assert not exists(student, database)


@pytest.mark.parametrize("days", [-1, 6.5])
def test_refuses_a_wait_that_could_break_the_7_day_promise(days: float) -> None:
    with pytest.raises(ValidationError):
        Settings(deletion_wait_days=days)


def test_running_the_job_twice_is_safe(person: SignIn, engine: Engine, database: str) -> None:
    student = person("Ravi", age=18)
    delete(student)
    days_pass(student, database, 7)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(delete_due_accounts, [engine, engine]))
    delete_due_accounts(engine)

    assert not exists(student, database)


def test_one_account_that_cannot_be_deleted_does_not_stop_the_rest(
    client: TestClient, person: SignIn, engine: Engine, database: str
) -> None:
    people = [person("Ravi", age=18) for _ in range(3)]
    stuck = min(people, key=lambda each: uuid.UUID(each.id))  # handled first
    for each in people:
        delete(each)
        days_pass(each, database, 7)

    with connect(database) as connection:
        connection.execute("CREATE TABLE blocker (id uuid REFERENCES accounts)")
        try:
            connection.execute("INSERT INTO blocker VALUES (%s)", (stuck.id,))
            with pytest.raises(DeletionFailed):  # so the job is retried and the failure is logged
                delete_due_accounts(engine)
        finally:
            connection.execute("DROP TABLE blocker")

    assert [exists(each, database) for each in people] == [each is stuck for each in people]
    delete_due_accounts(engine)
    assert not exists(stuck, database)


def test_a_large_backlog_is_cleared_in_one_run(
    person: SignIn, engine: Engine, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.services.deletion.BATCH", 2)
    people = [person("Ravi", age=18) for _ in range(5)]
    for each in people:
        delete(each)
        days_pass(each, database, 7)

    delete_due_accounts(engine)

    assert not any(exists(each, database) for each in people)


# Withdrawn consent


def test_withdrawing_consent_deletes_the_students_data_but_not_the_guardians(
    family: tuple[Person, Person], engine: Engine, database: str
) -> None:
    student, guardian = family
    assert withdraw(guardian, student).status_code == 204
    days_pass(student, database, 5)
    assert withdraw(guardian, student).status_code == 204  # repeating doesn't restart the wait
    assert status(student) == "withdrawn"  # they can still see why they have no access

    days_pass(student, database, 2)
    delete_due_accounts(engine)

    assert not exists(student, database)
    assert student.call("GET", "/v1/me").status_code == 401
    assert exists(guardian, database)
    assert guardian.call("GET", "/v1/guardian/students").json()["items"] == []


def test_a_student_can_delete_their_account_after_consent_is_withdrawn(
    family: tuple[Person, Person], engine: Engine, database: str
) -> None:
    student, guardian = family
    withdraw(guardian, student)
    days_pass(student, database, 5)

    assert delete(student).status_code == 204
    assert student.call("GET", "/v1/me").status_code == 401

    days_pass(student, database, 2)  # counted from the withdrawal
    delete_due_accounts(engine)
    assert not exists(student, database)


# Guardians


def test_a_guardian_sees_that_a_student_deleted_their_account(
    family: tuple[Person, Person],
) -> None:
    student, guardian = family
    delete(student)

    [shown] = guardian.call("GET", "/v1/guardian/students").json()["items"]
    assert shown["consent"] == "account_deleted"
    assert withdraw(guardian, student).status_code == 204  # harmless


def test_a_guardian_must_withdraw_consent_before_deleting_their_account(
    family: tuple[Person, Person], engine: Engine, database: str
) -> None:
    """Otherwise a student would carry on with nobody able to withdraw consent."""
    student, guardian = family
    refused = delete(guardian)
    assert refused.status_code == 409
    assert "withdraw" in refused.json()["message"].lower()
    assert guardian.call("GET", "/v1/me").status_code == 200
    assert student.next_step() is None

    withdraw(guardian, student)
    assert delete(guardian).status_code == 204

    days_pass(guardian, database, 7)
    delete_due_accounts(engine)
    assert not exists(guardian, database)
    assert status(student) == "withdrawn"


def test_a_guardian_can_delete_their_account_once_the_student_is_18(
    family: tuple[Person, Person], database: str
) -> None:
    student, guardian = family
    with connect(database) as connection:
        connection.execute(
            "UPDATE accounts SET date_of_birth = '2000-01-01' WHERE id = %s", (student.id,)
        )
    assert delete(guardian).status_code == 204


def test_a_guardian_cannot_approve_and_delete_at_the_same_moment(
    person: SignIn, inbox: Inbox
) -> None:
    for _ in range(5):
        student, guardian = person("Asha", age=16), person("Meera", age=45)
        token, version = link_for(student, inbox), notice_version(guardian)
        body = {"token": token, "notice_version": version}

        with ThreadPoolExecutor(2) as pool:
            approving = pool.submit(
                guardian.call, "POST", "/v1/consent/requests/approve", json=body
            )
            deleting = pool.submit(delete, guardian)
        approved = approving.result().status_code == 204

        assert approved != (deleting.result().status_code == 204)
        assert (student.next_step() is None) == approved


# Staff


def test_cannot_give_a_role_to_an_account_that_is_being_deleted(
    person: SignIn, engine: Engine
) -> None:
    leaving = person("Ravi")
    delete(leaving)
    with Session(engine) as session, pytest.raises(AccountNotFound):
        give_role(StaffRepository(session), uuid.UUID(leaving.id), Role.ADMIN, changed_by=None)


# Nothing is left behind


def test_every_table_says_what_happens_to_it() -> None:
    """Adding a table? List it in app/services/deletion.py."""
    assert DELETED.isdisjoint(KEPT)
    assert DELETED | KEPT.keys() == SQLModel.metadata.tables.keys()


def _work_on_a_problem(session: Session, account_id: uuid.UUID, *, working: str) -> None:
    """Rows only: what matters here is that they go."""
    code = uuid.uuid4().hex
    unit, content_set = Unit(subject_code=code, name=code), ContentSet(name=code)
    problem = Problem(content_set_id=content_set.id, code=code, concept_code=code)
    version = ProblemVersion(
        problem_id=problem.id,
        version=1,
        type="numeric",
        difficulty=1,
        content={},
        created_by=uuid.uuid4(),
        contributors=[],
    )
    attempt = Attempt(
        account_id=account_id,
        problem_version_id=version.id,
        problem_code=code,
        concept_code=code,
        working=working,
    )
    conversation = TutorConversation(account_id=account_id, attempt_id=attempt.id)
    for row in (
        Subject(code=code, name=code),
        unit,
        Chapter(code=code, unit_id=unit.id, name=code),
        Concept(code=code, chapter_code=code),
        content_set,
        problem,
        version,
        attempt,
        AttemptAnswer(
            account_id=account_id,
            attempt_id=attempt.id,
            request_id=uuid.uuid4(),
            number="5",
            result=Result.WRONG,
        ),
        SessionEvent(account_id=account_id, attempt_id=attempt.id, type="answered"),
        conversation,
        TutorTurn(
            account_id=account_id,
            conversation_id=conversation.id,
            request_id=uuid.uuid4(),
            text=working,
            reply=working,
        ),
    ):
        session.add(row)
        session.flush()
    session.commit()


def test_no_personal_data_is_left_behind(
    person: SignIn, inbox: Inbox, engine: Engine, database: str
) -> None:
    """If you added a table to DELETED, give this student a row in it below."""
    google_id, name = uuid.uuid4().hex, f"Asha {uuid.uuid4().hex}"
    email = f"{uuid.uuid4().hex}@example.com"
    student = person(name, age=16, sub=google_id, email=email)
    guardian = person("Meera", age=45)
    approve(guardian, link_for(student, inbox))
    with Session(engine) as session:
        give_role(StaffRepository(session), uuid.UUID(student.id), Role.AUTHOR, changed_by=None)
        grant_premium(
            PlanRepository(session),
            uuid.UUID(student.id),
            today_in_india(),
            changed_by=uuid.UUID(guardian.id),
        )
        _work_on_a_problem(session, uuid.UUID(student.id), working=f"By {name}, {email}")
    assert tables_mentioning(database, student.id) >= DELETED, "a table in DELETED wasn't tried"

    delete(student)
    days_pass(student, database, 7)
    delete_due_accounts(engine)

    for personal in (google_id, name, email):
        assert tables_mentioning(database, personal) == set()
    # Only the permanent records are left, and they hold nothing but the account's ID.
    records = {"consent_events", "staff_role_changes", "premium_changes"}
    assert tables_mentioning(database, student.id) == records
    assert records <= KEPT.keys()
