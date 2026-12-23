"""Attempting a Problem: opening, answering, marking and carrying on later."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.core.config import settings
from tests.consenting import notice_version
from tests.content.pack import (
    CONCEPT_FILE,
    NUMERIC,
    NUMERIC_FILE,
    PACK,
    import_content,
    query,
    refusal,
)
from tests.content.test_approval import CODE, approve_all, decide, edit
from tests.databases import connect
from tests.people import Person, SignIn
from tests.query_count import expect_queries

NUMERIC_CODE, SINGLE_CODE, MULTI_CODE = (f"PHY-TST-TORQUE_LEVER-000{n}" for n in (1, 2, 3))
ATTEMPTS = "/v1/student/attempts"

pytestmark = pytest.mark.usefixtures("free_concept")


@pytest.fixture
def free_concept(live_concept: None, approver: Person) -> None:
    path = f"/v1/staff/concepts/{CODE}/free"
    assert approver.call("PUT", path, json={"free": True}).status_code == 204


@pytest.fixture
def other_student(person: SignIn) -> Person:
    other = person("Kabir", age=20)
    body = {"notice_version": notice_version(other)}
    assert other.call("POST", "/v1/consent", json=body).status_code == 204
    return other


def open_problem(student: Person, problem: str = NUMERIC_CODE) -> Response:
    return student.call("POST", ATTEMPTS, json={"problem": problem})


def start(student: Person, problem: str = NUMERIC_CODE) -> str:
    """Open a Problem and return the Attempt's address."""
    response = open_problem(student, problem)
    assert response.status_code == 200, response.text
    return f"{ATTEMPTS}/{response.json()['id']}"


def answer(
    student: Person, attempt: str, value: float | str | list[str], request_id: str | None = None
) -> Response:
    """A number for a numerical Problem, or the chosen options."""
    given = {"options": value} if isinstance(value, list) else {"number": value}
    body = {"request_id": request_id or str(uuid.uuid4()), **given}
    return student.call("POST", f"{attempt}/answers", json=body)


def result(student: Person, attempt: str, value: float | str | list[str]) -> str:
    response = answer(student, attempt, value)
    assert response.status_code == 200, response.text
    marked: str = response.json()["result"]
    return marked


def save_working(student: Person, attempt: str, text: str) -> Response:
    return student.call("PUT", f"{attempt}/working", json={"text": text})


def read(student: Person, attempt: str) -> dict[str, Any]:
    response = student.call("GET", attempt)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def days_pass(database: str, days: int) -> None:
    with connect(database) as connection:
        connection.execute(
            "UPDATE attempts SET last_active_at = last_active_at - make_interval(days => %s)",
            (days,),
        )


# Opening a Problem


def test_opening_a_problem_shows_the_question(student: Person) -> None:
    opened = open_problem(student, SINGLE_CODE).json()

    assert opened["status"] == "open"
    assert opened["working"] == ""
    assert opened["answers"] == []
    problem = opened["problem"]
    assert (problem["code"], problem["concept"], problem["type"]) == (
        SINGLE_CODE,
        CODE,
        "mcq_single",
    )
    assert "Find the torque" in problem["question"]
    assert [option["key"] for option in problem["options"]] == ["A", "B", "C", "D"]
    assert problem["options"][2]["text"] == "1.50"


def test_a_numerical_problem_shows_its_unit(student: Person) -> None:
    problem = open_problem(student).json()["problem"]
    assert (problem["unit"], problem["options"]) == ("N m", [])


def test_opening_a_problem_again_carries_on_with_the_same_attempt(student: Person) -> None:
    first = start(student)
    save_working(student, first, "tau = r F")

    assert start(student) == first
    assert open_problem(student).json()["working"] == "tau = r F"


def test_opening_twice_at_once_makes_one_attempt(student: Person) -> None:
    with ThreadPoolExecutor() as pool:
        opened = set(pool.map(lambda _: start(student), range(4)))

    assert len(opened) == 1


def test_only_approved_problems_can_be_opened(student: Person, author: Person) -> None:
    draft = NUMERIC.replace("-0001", "-0009")
    import_content(
        author, {CONCEPT_FILE: PACK[CONCEPT_FILE], NUMERIC_FILE[:-9] + "0009.yaml": draft}
    )

    for code in (NUMERIC_CODE[:-4] + "0009", "PHY-TST-NOTHING-0001"):
        refused = open_problem(student, code)
        assert (refused.status_code, refused.json()["message"]) == (404, "Problem not found.")


def test_a_locked_concept_cannot_be_practised(student: Person, approver: Person) -> None:
    attempt = start(student)
    path = f"/v1/staff/concepts/{CODE}/free"
    assert approver.call("PUT", path, json={"free": False}).status_code == 204

    assert open_problem(student).status_code == 402
    assert answer(student, attempt, 2.5).status_code == 402
    assert save_working(student, attempt, "x").status_code == 402
    assert student.call("GET", attempt).status_code == 402
    assert student.call("GET", ATTEMPTS).status_code == 200  # their own list stays


# Marking


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (2.5, "correct"),
        ("2.5", "correct"),
        (2.51, "correct"),  # exactly on the edge: the tolerance is 0.01
        (2.49, "correct"),
        (2.511, "wrong"),
        (2.489, "wrong"),
        (-2.5, "wrong"),
        (5, "wrong"),
    ],
)
def test_a_number_is_marked_within_the_tolerance(
    student: Person, number: float | str, expected: str
) -> None:
    assert result(student, start(student), number) == expected


def test_a_likely_mistake_must_be_outside_the_tolerance(author: Person) -> None:
    """Uploads and marking must agree on what the tolerance means."""
    close = NUMERIC.replace("wrong_answer: 5", "wrong_answer: 2.51")
    assert refusal(author, {NUMERIC_FILE: close})["message"] == "This would be marked correct."


def test_one_option_is_marked(student: Person) -> None:
    attempt = start(student, SINGLE_CODE)
    assert result(student, attempt, ["A"]) == "wrong"
    assert result(student, attempt, ["D"]) == "correct"


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        (["B", "D"], "correct"),
        (["D", "B"], "correct"),
        (["B"], "partly_right"),
        (["A", "B"], "partly_right"),
        (["A", "B", "C", "D"], "partly_right"),
        (["A"], "wrong"),
        (["A", "C"], "wrong"),
    ],
)
def test_several_options_need_the_exact_set(
    student: Person, options: list[str], expected: str
) -> None:
    marked = answer(student, start(student, MULTI_CODE), options).json()

    assert marked["result"] == expected
    assert marked.keys() == {"id", "result", "status"}  # never which options were right


@pytest.mark.parametrize(
    ("problem", "value"),
    [
        (NUMERIC_CODE, ["A"]),
        (NUMERIC_CODE, "two"),
        (NUMERIC_CODE, "NaN"),
        (NUMERIC_CODE, "Infinity"),
        (SINGLE_CODE, 2.5),
        (SINGLE_CODE, ["A", "D"]),
        (MULTI_CODE, []),
        (MULTI_CODE, ["E"]),
        (MULTI_CODE, ["B", "B"]),
    ],
)
def test_an_answer_that_does_not_fit_the_problem_is_not_marked(
    student: Person, problem: str, value: float | str | list[str]
) -> None:
    attempt = start(student, problem)
    assert answer(student, attempt, value).status_code == 422
    assert read(student, attempt)["answers"] == []


def test_a_student_can_try_until_they_are_right(student: Person) -> None:
    attempt = start(student)
    assert result(student, attempt, 5) == "wrong"
    assert read(student, attempt)["status"] == "open"
    assert result(student, attempt, 2.5) == "correct"

    after = read(student, attempt)
    assert after["status"] == "solved"
    assert [(each["number"], each["result"]) for each in after["answers"]] == [
        ("5", "wrong"),
        ("2.5", "correct"),
    ]
    assert answer(student, attempt, 2.5).status_code == 409


def test_opening_a_solved_problem_starts_a_new_attempt(student: Person) -> None:
    solved = start(student)
    result(student, solved, 2.5)

    assert start(student) != solved
    assert read(student, solved)["status"] == "solved"


# Repeating a request


def test_repeating_an_answer_has_no_extra_effect(student: Person) -> None:
    attempt, request_id = start(student), str(uuid.uuid4())

    first = answer(student, attempt, 2.5, request_id)
    again = answer(student, attempt, 2.5, request_id)

    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json() == first.json()
    assert len(read(student, attempt)["answers"]) == 1


def test_one_answer_sent_many_times_at_once_counts_once(student: Person) -> None:
    attempt, request_id = start(student), str(uuid.uuid4())
    with ThreadPoolExecutor() as pool:
        sent = list(pool.map(lambda _: answer(student, attempt, 5, request_id), range(4)))

    assert {each.status_code for each in sent} == {200}
    assert len({each.json()["id"] for each in sent}) == 1
    assert len(read(student, attempt)["answers"]) == 1


def test_a_request_id_cannot_carry_a_different_answer(student: Person) -> None:
    attempt, request_id = start(student), str(uuid.uuid4())
    answer(student, attempt, 5, request_id)

    assert answer(student, attempt, 2.5, request_id).status_code == 409


# Carrying on later


def test_carrying_on_from_another_device(person: SignIn) -> None:
    google_id = uuid.uuid4().hex
    laptop = person("Asha", age=20, sub=google_id)
    laptop.call("POST", "/v1/consent", json={"notice_version": notice_version(laptop)})
    attempt = start(laptop, MULTI_CODE)
    save_working(laptop, attempt, "Torque is $rF\\sin\\theta$")
    result(laptop, attempt, ["B"])

    phone = person("Asha", sub=google_id)
    [listed] = phone.call("GET", ATTEMPTS, params={"status": "open"}).json()["items"]
    resumed = read(phone, f"{ATTEMPTS}/{listed['id']}")

    assert resumed["working"] == "Torque is $rF\\sin\\theta$"
    assert [each["options"] for each in resumed["answers"]] == [["B"]]
    assert "Find the torque" in resumed["problem"]["question"]


def test_working_has_a_limit(student: Person) -> None:
    attempt = start(student)
    assert save_working(student, attempt, "x" * 20_000).status_code == 204
    assert save_working(student, attempt, "x" * 20_001).status_code == 422
    assert len(read(student, attempt)["working"]) == 20_000


def test_an_attempt_keeps_the_version_it_started_with(
    student: Person, author: Person, approver: Person
) -> None:
    attempt = start(student)
    versions = approver.call(
        "GET", "/v1/staff/content/problems", params={"status": "approved", "concept": CODE}
    ).json()["items"]
    [live] = [each for each in versions if each["code"] == NUMERIC_CODE]
    full = approver.call("GET", f"/v1/staff/content/problems/{live['id']}").json()
    changed = edit(
        author,
        "problems",
        full,
        stem="A different question. Find the torque.",
        answer={"value": 7, "unit": "N m", "tolerance": 0.01},
    ).json()
    assert decide(approver, "problems", changed).status_code == 204

    assert "different" not in read(student, attempt)["problem"]["question"]
    assert result(student, attempt, 2.5) == "correct"
    assert "different" in open_problem(student).json()["problem"]["question"]


def test_an_open_attempt_survives_a_new_content_set(
    student: Person, author: Person, approver: Person
) -> None:
    attempt = start(student, SINGLE_CODE)
    smaller = {name: PACK[name] for name in (CONCEPT_FILE, NUMERIC_FILE)}
    import_content(author, smaller, content_set="regenerated-v1")
    approve_all(approver)
    path = f"/v1/staff/concepts/{CODE}/live-set"
    body = {"content_set": "regenerated-v1"}
    assert approver.call("PUT", path, json=body).status_code == 204

    assert open_problem(student, SINGLE_CODE).status_code == 200  # carries on
    assert result(student, attempt, ["D"]) == "correct"
    assert open_problem(student, SINGLE_CODE).status_code == 404  # but can't start again


def test_an_attempt_becomes_read_only_after_30_days(student: Person, database: str) -> None:
    attempt = start(student)
    save_working(student, attempt, "tau = r F")
    days_pass(database, 31)

    assert read(student, attempt)["status"] == "read_only"
    assert read(student, attempt)["working"] == "tau = r F"
    assert answer(student, attempt, 2.5).status_code == 409
    assert save_working(student, attempt, "more").status_code == 409
    assert start(student) != attempt


def test_any_work_keeps_an_attempt_open(student: Person, database: str) -> None:
    attempt = start(student)
    days_pass(database, 29)
    save_working(student, attempt, "still here")
    days_pass(database, 29)

    assert result(student, attempt, 2.5) == "correct"


def test_the_read_only_period_is_a_setting(
    student: Person, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "attempt_open_days", 5)
    attempt = start(student)
    days_pass(database, 6)

    assert read(student, attempt)["status"] == "read_only"


# The list


def test_attempts_come_in_pages_newest_first(student: Person) -> None:
    for code in (NUMERIC_CODE, SINGLE_CODE, MULTI_CODE):
        start(student, code)

    first = student.call("GET", ATTEMPTS, params={"limit": 2}).json()
    second = student.call("GET", ATTEMPTS, params={"limit": 2, "after": first["next"]}).json()

    assert [each["problem"] for each in first["items"]] == [MULTI_CODE, SINGLE_CODE]
    assert [each["problem"] for each in second["items"]] == [NUMERIC_CODE]
    assert second["next"] is None
    assert first["items"][0].keys() == {
        *("id", "problem", "concept", "status", "started_at", "last_active_at")
    }
    assert student.call("GET", ATTEMPTS, params={"limit": 101}).status_code == 422


def test_the_list_can_show_only_open_attempts(student: Person, database: str) -> None:
    start(student, SINGLE_CODE)
    days_pass(database, 31)
    result(student, start(student), 2.5)
    unfinished = start(student, MULTI_CODE)

    [listed] = student.call("GET", ATTEMPTS, params={"status": "open"}).json()["items"]

    assert unfinished.endswith(listed["id"])


def test_listing_more_attempts_takes_no_more_queries(student: Person) -> None:
    start(student)
    before = _list_queries(student)
    start(student, SINGLE_CODE)
    start(student, MULTI_CODE)
    assert _list_queries(student) == before


def _list_queries(student: Person) -> int:
    for expected in range(20):
        try:
            with expect_queries(expected):
                assert student.call("GET", ATTEMPTS).status_code == 200
        except AssertionError:
            continue
        return expected
    raise AssertionError("more than 19 queries")


# Privacy


def test_nobody_else_can_reach_an_attempt(
    client: TestClient, student: Person, other_student: Person, approver: Person
) -> None:
    attempt = start(student)
    save_working(student, attempt, "private")

    assert client.get(attempt).status_code == 401
    assert approver.call("GET", attempt).status_code == 403  # staff have no way in
    for refused in (
        other_student.call("GET", attempt),
        answer(other_student, attempt, 2.5),
        save_working(other_student, attempt, "mine now"),
    ):
        assert (refused.status_code, refused.json()["message"]) == (404, "Attempt not found.")
    assert other_student.call("GET", ATTEMPTS).json()["items"] == []
    assert read(student, attempt)["working"] == "private"


def test_nothing_gives_the_answer_away(student: Person) -> None:
    seen = ""
    for code, wrong in ((NUMERIC_CODE, 5), (SINGLE_CODE, ["A"]), (MULTI_CODE, ["B"])):
        seen += open_problem(student, code).text
        attempt = start(student, code)
        seen += answer(student, attempt, wrong).text
        seen += student.call("GET", attempt).text
    seen += student.call("GET", ATTEMPTS).text

    for secret in (
        *("solution", "hint", "misconception", "tolerance", "FULL_FORCE", "explanation"),
        *("perpendicular", "2.5", "Which part of the force", "starter", "correct"),
    ):
        assert secret not in seen


# The record


def test_every_action_is_recorded_as_an_event(student: Person, database: str) -> None:
    attempt, request_id = start(student), str(uuid.uuid4())
    start(student)  # carrying on is an event too
    save_working(student, attempt, "Asha's own words")
    answer(student, attempt, 5, request_id)
    answer(student, attempt, 5, request_id)  # a repeat is not
    result(student, attempt, 2.5)

    rows = query(database, "SELECT type, account_id::text FROM session_events ORDER BY id")

    assert [row[0] for row in rows] == [
        *("attempt_started", "attempt_resumed", "working_saved", "answered", "answered")
    ]
    assert {row[1] for row in rows} == {student.id}
    details = str(query(database, "SELECT details FROM session_events"))
    assert "own words" not in details  # working has its own retention rule


def test_attempts_go_with_the_account(student: Person, database: str) -> None:
    attempt = start(student)
    save_working(student, attempt, "tau")
    result(student, attempt, 5)

    with connect(database) as connection:
        connection.execute("DELETE FROM accounts WHERE id = %s", (student.id,))

    for table in ("attempts", "attempt_answers", "session_events"):
        assert query(database, f"SELECT 1 FROM {table}") == []  # noqa: S608
