"""The tutor playground, for developers. See docs/specs/tutor-playground.md."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.services.playground import recorder
from app.services.tutor.desk import TutorDesk
from tests.ai_providers import FakeProvider
from tests.conftest import StartApp
from tests.content.test_approval import public
from tests.content.test_attempts import NUMERIC_CODE, start
from tests.content.test_tutor import STUCK
from tests.people import Person
from tests.tutoring import instructions_to, say, turns, will_choose

QUESTION = "Which way does the force push?"
SAMPLE = "/v1/catalogue/concepts/PHY.PLAYGROUND.TORQUE/problems"


def new_student(client: TestClient) -> Person:
    response = client.post("/dev/tutor/students")
    assert response.status_code == 201, response.text
    headers = {"authorization": f"Bearer {response.json()['session_token']}"}
    me = client.get("/v1/me", headers=headers).json()
    return Person(client, headers, me["id"], me["email"])


def records(student: Person, attempt: str) -> list[dict[str, Any]]:
    response = student.call("GET", f"/dev/tutor/attempts/{attempt.rsplit('/', 1)[1]}/records")
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


# Getting ready


@pytest.mark.usefixtures("live_concept")
def test_a_made_up_student_can_open_any_problem_at_once(client: TestClient) -> None:
    """The Concept isn't free, so this also needs Premium."""
    student = new_student(client)

    assert student.next_step() is None
    assert start(student)


def test_every_student_is_a_new_one(client: TestClient) -> None:
    assert new_student(client).id != new_student(client).id


def test_it_says_which_models_are_set_up(client: TestClient, chooser: FakeProvider) -> None:
    assert client.post("/dev/tutor/students").json()["models"] == [
        {"job": "tutor_decide", "provider": "openai", "model": "tiny"},
        {"job": "tutor", "provider": "openai", "model": "small"},
    ]


def test_sample_problems_can_be_used_at_once(client: TestClient) -> None:
    assert public(client, "/v1/catalogue/chapters") == []
    for _ in range(2):  # the second time changes nothing
        assert client.post("/dev/tutor/samples").status_code == 204

        samples = [each["code"] for each in public(client, SAMPLE)]
        assert samples == [f"PHY-PLAYGROUND-TORQUE-000{number}" for number in (1, 2, 3)]
    student = new_student(client)
    for code in samples:
        assert start(student, code)


# Seeing why


@pytest.mark.usefixtures("live_concept")
def test_a_record_shows_how_a_reply_was_made(
    client: TestClient, ai: FakeProvider, chooser: FakeProvider
) -> None:
    will_choose(chooser, "unlock_hint", mistake="FULL_FORCE")
    ai.will_stream("Look at ", "the Hint.")
    student = new_student(client)
    attempt = start(student)
    say(student, attempt, STUCK)

    [record] = records(student, attempt)
    assert record["turn_id"] == turns(student, attempt)[0]["id"]
    assert record["allowed"] == ["ask", "explain", "unlock_hint", "suggest_retry"]
    assert record["choice"] == {
        "action": "unlock_hint",
        "mistake": "FULL_FORCE",
        "unlisted_mistake": None,
        "problem": None,
    }
    assert record["reply"] == "Look at the Hint."
    assert (record["fell_back"], record["stopped"], record["failed"]) == (False, False, False)

    decide, write = record["calls"]
    assert (decide["job"], decide["model"]) == ("tutor_decide", "tiny")
    assert (write["job"], write["model"]) == ("tutor", "small")
    assert decide["instructions"] == instructions_to(chooser)
    assert write["instructions"] == instructions_to(ai)
    assert '"unlock_hint"' in decide["answer"]
    assert write["answer"] == "Look at the Hint."
    for call in (decide, write):
        assert call["messages"] == [{"role": "user", "text": STUCK}]
        assert (call["input_tokens"], call["output_tokens"]) == (12, 30)
        assert call["cost_inr"] == 0
        assert call["duration_ms"] > 0
        assert call["error"] is None


@pytest.mark.usefixtures("live_concept")
def test_a_record_shows_what_the_answer_check_held_back(
    client: TestClient, ai: FakeProvider, chooser: FakeProvider
) -> None:
    will_choose(chooser, "explain")
    ai.will_stream("Think about the angle. ", "The answer is 2.5. ", "Well done.")
    student = new_student(client)
    attempt = start(student)
    heard = say(student, attempt, STUCK)

    [record] = records(student, attempt)
    assert record["stopped"] is True
    assert record["reply"] == heard.text
    assert "2.5" not in heard.text
    assert "The answer is 2.5." in record["calls"][-1]["answer"]


@pytest.mark.usefixtures("live_concept")
def test_a_record_shows_a_choice_that_was_refused(
    client: TestClient, ai: FakeProvider, chooser: FakeProvider
) -> None:
    will_choose(chooser, "offer_fresh_problem", problem=NUMERIC_CODE)
    ai.will_stream(QUESTION)
    student = new_student(client)
    attempt = start(student)
    say(student, attempt, STUCK)

    [record] = records(student, attempt)
    assert [call["job"] for call in record["calls"]] == ["tutor_decide", "tutor_decide", "tutor"]
    assert record["fell_back"] is True
    assert record["choice"]["action"] == "ask"


@pytest.mark.usefixtures("live_concept")
def test_a_record_shows_a_failure(
    client: TestClient, ai: FakeProvider, chooser: FakeProvider
) -> None:
    chooser.will_fail(401)
    student = new_student(client)
    attempt = start(student)
    assert say(student, attempt, STUCK).ending == "error"

    [record] = records(student, attempt)
    assert record["failed"] is True
    assert record["choice"] is None
    assert [call["error"] for call in record["calls"]] == ["rejected"]


@pytest.mark.usefixtures("live_concept")
def test_only_the_latest_records_are_kept(
    client: TestClient, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch, start_app: StartApp
) -> None:
    monkeypatch.setattr(recorder, "KEPT", 2)
    client = start_app()
    ai.will_stream(QUESTION)
    student = new_student(client)
    attempt = start(student)
    for text in ("one", "two", "three"):
        say(student, attempt, text)

    asked = [record["calls"][-1]["messages"][-1]["text"] for record in records(student, attempt)]
    assert asked == ["two", "three"]


# Who can see it


@pytest.mark.usefixtures("live_concept")
def test_nobody_sees_another_students_records(client: TestClient, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    student = new_student(client)
    attempt = start(student)
    say(student, attempt, STUCK)
    path = f"/dev/tutor/attempts/{attempt.rsplit('/', 1)[1]}/records"

    assert client.get(path).status_code == 401
    assert new_student(client).call("GET", path).status_code == 404


def test_it_does_not_exist_outside_local(
    start_app: StartApp, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "env", "production")
    client = start_app(database_url=database)

    assert client.post("/dev/tutor/students").status_code == 404
    assert client.post("/dev/tutor/samples").status_code == 404
    assert client.get(f"/dev/tutor/attempts/{uuid.uuid4()}/records").status_code == 404
    assert type(client.app.state.tutor) is TutorDesk  # type: ignore[attr-defined]
