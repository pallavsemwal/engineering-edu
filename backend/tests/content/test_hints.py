"""Help that builds up step by step, and what it means for a solve."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from httpx2 import Response

from app.core.config import settings
from tests.content.pack import CONCEPT_FILE, NUMERIC, NUMERIC_FILE, PACK, import_content, query
from tests.content.test_approval import CODE, approve_all
from tests.content.test_attempts import (
    MULTI_CODE,
    SINGLE_CODE,
    answer,
    days_pass,
    read,
    result,
    start,
)
from tests.people import Person

pytestmark = pytest.mark.usefixtures("free_concept")

HINTS = [
    ("nudge", "If you pushed along the lever, would it turn?"),
    ("principle", "Only the perpendicular part of the force counts."),
    ("guided_step", r"Work out $10\sin 30^\circ$ first."),
    ("walkthrough", "Multiply the perpendicular part by the lever arm."),
]


def unlock(student: Person, attempt: str, number: int) -> Response:
    return student.call("PUT", f"{attempt}/hints/{number}")


def unlock_all(student: Person, attempt: str) -> None:
    for number in (1, 2, 3, 4):
        assert unlock(student, attempt, number).status_code == 200


def solution(student: Person, attempt: str) -> Response:
    return student.call("POST", f"{attempt}/solution")


def fresh_problem(student: Person, attempt: str) -> Response:
    return student.call("GET", f"{attempt}/fresh-problem")


def offered(student: Person, attempt: str) -> str | None:
    response = fresh_problem(student, attempt)
    assert response.status_code == 200, response.text
    problem: dict[str, Any] | None = response.json()["problem"]
    return None if problem is None else problem["code"]


# Hints


def test_hints_unlock_one_by_one_in_order(student: Person) -> None:
    attempt = start(student)
    before = read(student, attempt)
    assert (before["hints"], before["hints_left"]) == ([], 4)

    for number, (kind, text) in enumerate(HINTS, start=1):
        shown = unlock(student, attempt, number).json()
        assert (shown["number"], shown["kind"], shown["text"].strip()) == (number, kind, text)

    after = read(student, attempt)
    assert [hint["kind"] for hint in after["hints"]] == [kind for kind, _ in HINTS]
    assert after["hints_left"] == 0


def test_a_hint_cannot_be_skipped(student: Person) -> None:
    attempt = start(student)
    assert unlock(student, attempt, 2).status_code == 409
    unlock(student, attempt, 1)
    assert unlock(student, attempt, 3).status_code == 409
    assert unlock(student, attempt, 5).status_code == 422
    assert len(read(student, attempt)["hints"]) == 1


def test_asking_again_for_the_same_hint_unlocks_nothing_more(student: Person) -> None:
    """A double tap or a lost reply must not cost the student a Hint."""
    attempt = start(student)
    with ThreadPoolExecutor() as pool:
        shown = list(pool.map(lambda _: unlock(student, attempt, 1), range(4)))

    assert {each.status_code for each in shown} == {200}
    assert {each.json()["kind"] for each in shown} == {"nudge"}
    assert read(student, attempt)["hints_left"] == 3


def test_locked_hints_and_the_solution_are_never_sent(student: Person) -> None:
    attempt = start(student)
    seen = unlock(student, attempt, 1).text + student.call("GET", attempt).text
    seen += solution(student, attempt).text + answer(student, attempt, 5).text

    for secret in ("perpendicular", "Work out", "Multiply", "2.5"):
        assert secret not in seen


def test_hints_come_from_the_version_the_attempt_started_with(
    student: Person, author: Person, approver: Person
) -> None:
    attempt = start(student)
    newer = NUMERIC.replace("version: 1", "version: 2").replace(
        "If you pushed along the lever, would it turn?", "A newer nudge."
    )
    import_content(author, {CONCEPT_FILE: PACK[CONCEPT_FILE], NUMERIC_FILE: newer})
    approve_all(approver)

    assert "newer" not in unlock(student, attempt, 1).json()["text"]


# The solution


def test_the_solution_needs_every_hint_and_one_more_try(student: Person) -> None:
    attempt = start(student)
    result(student, attempt, 5)
    assert solution(student, attempt).status_code == 409

    unlock_all(student, attempt)
    refused = solution(student, attempt)  # the earlier try doesn't count
    assert refused.status_code == 409
    assert "try" in refused.json()["message"]
    assert read(student, attempt)["solution_unlocked"] is False

    result(student, attempt, 4)
    assert read(student, attempt)["solution_unlocked"] is True
    shown = solution(student, attempt)
    assert shown.status_code == 200
    steps = shown.json()["steps"]
    assert len(steps) == 2
    assert "perpendicular" in steps[0]["text"]
    assert "2.5" in steps[1]["latex"]


def test_both_limits_are_settings(student: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "solution_needs_hints", 2)
    monkeypatch.setattr(settings, "solution_needs_tries", 2)
    attempt = start(student)
    unlock(student, attempt, 1)
    unlock(student, attempt, 2)

    result(student, attempt, 5)
    assert solution(student, attempt).status_code == 409
    result(student, attempt, 4)
    assert solution(student, attempt).status_code == 200


def test_an_extra_hint_does_not_lock_the_solution_again(
    student: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "solution_needs_hints", 1)
    attempt = start(student)
    unlock(student, attempt, 1)
    result(student, attempt, 5)
    unlock(student, attempt, 2)

    assert read(student, attempt)["solution_unlocked"] is True


def test_repeating_one_answer_is_not_another_try(
    student: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "solution_needs_tries", 2)
    attempt = start(student)
    unlock_all(student, attempt)
    request_id = "7d9f3c52-6c9b-4c39-9d5e-0d5b5c0f6a11"

    answer(student, attempt, 5, request_id)
    answer(student, attempt, 5, request_id)

    assert solution(student, attempt).status_code == 409


def test_the_solution_is_open_once_the_problem_is_solved(student: Person) -> None:
    """There is nothing left to give away, and it doesn't change how it was solved."""
    attempt = start(student)
    result(student, attempt, 2.5)

    assert solution(student, attempt).status_code == 200
    assert read(student, attempt)["solve"] == "independent"


# Assisted and Independent Solves


def test_a_solve_without_help_is_independent(student: Person) -> None:
    attempt = start(student)
    assert read(student, attempt)["solve"] is None
    result(student, attempt, 5)
    result(student, attempt, 2.5)

    assert read(student, attempt)["solve"] == "independent"


def test_one_hint_makes_a_solve_assisted(student: Person) -> None:
    """Even before the first answer."""
    attempt = start(student)
    unlock(student, attempt, 1)
    assert read(student, attempt)["solve"] is None
    result(student, attempt, 2.5)

    assert read(student, attempt)["solve"] == "assisted"


def test_a_solve_after_the_solution_is_assisted(
    student: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "solution_needs_hints", 0)
    attempt = start(student)
    result(student, attempt, 5)
    assert solution(student, attempt).status_code == 200
    result(student, attempt, 2.5)

    assert read(student, attempt)["solve"] == "assisted"


def test_a_solved_attempt_has_no_more_hints(student: Person) -> None:
    attempt = start(student)
    result(student, attempt, 2.5)

    assert unlock(student, attempt, 1).status_code == 409
    assert read(student, attempt)["solve"] == "independent"


def test_a_hint_and_an_answer_at_once_agree(student: Person) -> None:
    """Whichever comes first decides, and the Attempt never contradicts itself."""
    attempt = start(student)
    with ThreadPoolExecutor() as pool:
        hint = pool.submit(unlock, student, attempt, 1)
        pool.submit(answer, student, attempt, 2.5).result()

    after = read(student, attempt)
    helped = hint.result().status_code == 200
    assert (after["solve"], len(after["hints"])) == (
        ("assisted", 1) if helped else ("independent", 0)
    )


# Fresh Problems


def test_a_fresh_problem_is_offered_after_an_assisted_solve(student: Person) -> None:
    attempt = start(student)
    unlock(student, attempt, 1)
    assert fresh_problem(student, attempt).status_code == 409  # still working on this one
    result(student, attempt, 2.5)

    offer = fresh_problem(student, attempt).json()["problem"]
    assert offer == {
        "code": SINGLE_CODE,
        "type": "mcq_single",
        "difficulty": 2,
        "estimated_minutes": 3.0,
    }
    assert offered(student, attempt) == SINGLE_CODE  # the same until they open it
    assert read(student, start(student, SINGLE_CODE))["fresh"] is True


def test_a_fresh_problem_is_offered_once_the_solution_was_opened(
    student: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retyping the answer they were just shown would teach them nothing."""
    monkeypatch.setattr(settings, "solution_needs_hints", 0)
    attempt = start(student)
    result(student, attempt, 5)
    assert fresh_problem(student, attempt).status_code == 409
    solution(student, attempt)

    assert offered(student, attempt) == SINGLE_CODE


def test_a_fresh_problem_is_close_in_difficulty(
    student: Person, author: Person, approver: Person
) -> None:
    harder = PACK[f"{NUMERIC_FILE[:-9]}0002.yaml"]
    harder = harder.replace("version: 1", "version: 2").replace("difficulty: 2", "difficulty: 5")
    import_content(
        author, {CONCEPT_FILE: PACK[CONCEPT_FILE], f"{NUMERIC_FILE[:-9]}0002.yaml": harder}
    )
    approve_all(approver)
    attempt = start(student)
    result(student, attempt, 2.5)

    assert offered(student, attempt) == MULTI_CODE


def test_a_problem_that_was_opened_is_not_fresh(student: Person) -> None:
    """Seeing the question is enough, even if they never answered it."""
    start(student, SINGLE_CODE)
    attempt = start(student)
    result(student, attempt, 2.5)

    assert offered(student, attempt) == MULTI_CODE


def test_says_when_no_unseen_problems_are_left(student: Person, author: Person) -> None:
    draft = NUMERIC.replace("-0001", "-0004")
    import_content(
        author, {CONCEPT_FILE: PACK[CONCEPT_FILE], f"{NUMERIC_FILE[:-9]}0004.yaml": draft}
    )
    for code in (SINGLE_CODE, MULTI_CODE):
        start(student, code)
    attempt = start(student)
    result(student, attempt, 2.5)

    assert fresh_problem(student, attempt).json() == {"problem": None}


def test_a_repeat_is_never_fresh(student: Person, database: str) -> None:
    first = start(student)
    assert read(student, first)["fresh"] is True
    result(student, first, 2.5)
    assert read(student, start(student))["fresh"] is False

    start(student, SINGLE_CODE)
    days_pass(database, 31)
    assert read(student, start(student, SINGLE_CODE))["fresh"] is False


def test_what_others_have_seen_does_not_matter(student: Person, other_student: Person) -> None:
    start(other_student, SINGLE_CODE)
    attempt = start(student)
    result(student, attempt, 2.5)

    assert offered(student, attempt) == SINGLE_CODE


# The same rules as the rest of an Attempt


def test_help_is_only_for_the_students_own_attempt(student: Person, other_student: Person) -> None:
    attempt = start(student)
    for refused in (
        unlock(other_student, attempt, 1),
        solution(other_student, attempt),
        fresh_problem(other_student, attempt),
    ):
        assert (refused.status_code, refused.json()["message"]) == (404, "Attempt not found.")
    assert read(student, attempt)["hints"] == []


def test_a_locked_concept_gives_no_help(student: Person, approver: Person) -> None:
    attempt = start(student)
    approver.call("PUT", f"/v1/staff/concepts/{CODE}/free", json={"free": False})

    for refused in (
        unlock(student, attempt, 1),
        solution(student, attempt),
        fresh_problem(student, attempt),
    ):
        assert refused.status_code == 402


def test_a_read_only_attempt_keeps_its_hints_but_unlocks_no_more(
    student: Person, database: str
) -> None:
    attempt = start(student)
    unlock(student, attempt, 1)
    days_pass(database, 31)

    assert unlock(student, attempt, 2).status_code == 409
    assert len(read(student, attempt)["hints"]) == 1


def test_a_read_only_attempt_shows_its_solution_only_if_it_was_opened(
    student: Person, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asking for it must not bring the Attempt back to life either."""
    monkeypatch.setattr(settings, "solution_needs_hints", 0)
    never_opened, opened = start(student), start(student, SINGLE_CODE)
    result(student, never_opened, 5)
    answer(student, opened, ["C"])
    assert solution(student, opened).status_code == 200
    days_pass(database, 31)

    assert read(student, never_opened)["solution_unlocked"] is False
    assert solution(student, never_opened).status_code == 409
    assert solution(student, opened).status_code == 200
    for attempt in (never_opened, opened):
        assert read(student, attempt)["status"] == "read_only"


def test_help_is_recorded_as_events(student: Person, database: str) -> None:
    attempt = start(student)
    unlock(student, attempt, 1)
    unlock(student, attempt, 1)  # a repeat is not another event
    result(student, attempt, 2.5)
    solution(student, attempt)
    solution(student, attempt)

    rows = query(database, "SELECT type, details FROM session_events ORDER BY id")

    assert [row[0] for row in rows] == [
        *("attempt_started", "hint_unlocked", "answered", "solution_opened")
    ]
    assert rows[1][1] == {"number": 1}
