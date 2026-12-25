"""How many replies a student gets from the tutor each day."""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from datetime import time as clock
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.core.config import settings
from app.services.accounts import INDIA
from tests.ai_providers import FakeProvider
from tests.content.pack import query
from tests.content.test_attempts import (
    MULTI_CODE,
    NUMERIC_CODE,
    SINGLE_CODE,
    read,
    result,
    start,
)
from tests.content.test_hints import solution, unlock, unlock_all
from tests.content.test_plan_access import grant, premium, today
from tests.databases import connect
from tests.people import Person
from tests.tutoring import conversation, say, turns, will_choose

pytestmark = pytest.mark.usefixtures("free_concept")

STUCK = "I multiplied the whole force by the length."
QUESTION = "Which way does the force push?"


@pytest.fixture(autouse=True)
def replies(ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)


def allowance(student: Person, attempt: str) -> dict[str, Any]:
    found: dict[str, Any] = conversation(student, attempt)["replies"]
    return found


def left(student: Person, attempt: str) -> int:
    count: int = allowance(student, attempt)["left"]
    return count


def use_up(database: str, student: Person, attempt: str, replies: int) -> None:
    """Finished replies from earlier today, without waiting for the AI each time."""
    conversation_id = uuid.uuid4()
    with connect(database) as connection:
        connection.execute(
            "INSERT INTO tutor_conversations (id, account_id, attempt_id, started_at) "
            "VALUES (%s, %s, %s, now())",
            (conversation_id, student.id, attempt.rsplit("/", 1)[-1]),
        )
        connection.execute(
            "INSERT INTO tutor_turns "
            "(id, account_id, conversation_id, request_id, text, reply, status, created_at) "
            "SELECT gen_random_uuid(), %s, %s, gen_random_uuid(), 'Why?', 'Think.', 'done', now() "
            "FROM generate_series(1, %s)",
            (student.id, conversation_id, replies),
        )


def next_midnight() -> datetime:
    return datetime.combine(today() + timedelta(days=1), clock.min, INDIA)


# Each plan's limit


def test_a_free_student_gets_15_replies_a_day(
    student: Person, database: str, ai: FakeProvider
) -> None:
    attempt = start(student)
    assert allowance(student, attempt)["limit"] == 15
    use_up(database, student, attempt, 14)

    last = say(student, attempt, STUCK)
    refused = say(student, attempt, "And then?")

    assert (last.ending, last.last["replies"]["left"]) == ("done", 0)
    assert (refused.status, refused.code) == (429, "daily_limit_reached")
    assert "15" in refused.message
    assert "Hint" in refused.message
    assert len(ai.requests) == 1
    assert len(turns(student, attempt)) == 15  # the refused message isn't saved


def test_a_premium_student_gets_60(student: Person, admin: Person, database: str) -> None:
    grant(admin, student, today())
    attempt = start(student)
    assert allowance(student, attempt)["limit"] == 60
    use_up(database, student, attempt, 59)

    assert say(student, attempt, STUCK).last["replies"]["left"] == 0
    assert say(student, attempt, STUCK).code == "daily_limit_reached"


def test_the_limits_are_settings(
    student: Person, admin: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    monkeypatch.setattr(settings, "tutor_replies_premium", 3)
    monkeypatch.setattr(settings, "tutor_notice_premium", 2)
    attempt = start(student)

    assert say(student, attempt, "one").last["replies"]["left"] == 0
    assert say(student, attempt, "two").code == "daily_limit_reached"
    grant(admin, student, today())
    assert say(student, attempt, "two").last["replies"]["notice"]


def test_premium_students_get_a_notice_from_the_50th_reply(
    student: Person, admin: Person, database: str
) -> None:
    grant(admin, student, today())
    attempt = start(student)
    use_up(database, student, attempt, 48)

    notices = [say(student, attempt, STUCK).last["replies"]["notice"] for _ in range(3)]

    assert notices[0] is None
    assert "10" in notices[1]
    assert "9" in notices[2]
    assert allowance(student, attempt)["notice"] == notices[2]


def test_free_students_get_no_notice(
    student: Person, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_notice_premium", 1)
    attempt = start(student)
    use_up(database, student, attempt, 13)

    replies = say(student, attempt, STUCK).last["replies"]

    assert (replies["left"], replies["notice"]) == (1, None)
    assert allowance(student, attempt) == replies


def test_each_plan_has_its_own_notice_setting(
    student: Person, admin: Person, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_notice_free", 10)
    monkeypatch.setattr(settings, "tutor_notice_premium", None)
    attempt = start(student)
    use_up(database, student, attempt, 10)

    assert "5" in allowance(student, attempt)["notice"]
    grant(admin, student, today())
    assert allowance(student, attempt)["notice"] is None


def test_changing_plan_keeps_todays_count(student: Person, admin: Person, database: str) -> None:
    attempt = start(student)
    use_up(database, student, attempt, 20)
    assert left(student, attempt) == 0  # never below

    grant(admin, student, today())
    assert left(student, attempt) == 40

    assert admin.call("DELETE", premium(student)).status_code == 204
    assert say(student, attempt, STUCK).code == "daily_limit_reached"


# What is counted


def test_every_attempt_counts_together_but_students_do_not(
    student: Person, other_student: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 2)
    first, second = start(student), start(student, SINGLE_CODE)
    say(student, first, STUCK)
    say(student, second, STUCK)

    assert say(student, first, STUCK).status == 429
    assert say(student, second, STUCK).status == 429
    assert say(other_student, start(other_student), STUCK).status == 200


def test_the_limit_resets_at_midnight_in_india(
    student: Person, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    attempt = start(student)
    say(student, attempt, STUCK)
    midnight = next_midnight() - timedelta(days=1)

    def sent_at(moment: datetime) -> None:
        with connect(database) as connection:
            connection.execute("UPDATE tutor_turns SET created_at = %s", (moment,))

    sent_at(midnight)
    refused = say(student, attempt, STUCK)
    assert refused.status == 429
    wait = (next_midnight() - datetime.now(INDIA)).total_seconds()
    assert refused.retry_after == pytest.approx(wait, abs=5)
    assert datetime.fromisoformat(allowance(student, attempt)["resets_at"]) == next_midnight()

    sent_at(midnight - timedelta(seconds=1))
    assert left(student, attempt) == 1
    assert say(student, attempt, STUCK).status == 200


def test_the_time_zone_is_a_setting(student: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    dubai = ZoneInfo("Asia/Dubai")
    monkeypatch.setattr(settings, "tutor_reset_timezone", dubai)

    resets_at = datetime.fromisoformat(allowance(student, start(student))["resets_at"])

    assert resets_at.astimezone(dubai).time() == clock.min
    assert resets_at > datetime.now(dubai)


@pytest.mark.parametrize("sent", [(), ("One thing. ", "Then")])
def test_a_failed_reply_does_not_use_one_up(
    student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch, sent: tuple[str, ...]
) -> None:
    """Even if some of it arrived."""
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    ai.plan.clear()
    ai.will_stream(*sent, ending="refused")
    ai.will_stream(QUESTION)
    attempt = start(student)

    assert say(student, attempt, STUCK).ending == "error"
    assert left(student, attempt) == 1
    assert say(student, attempt, STUCK).ending == "done"
    assert say(student, attempt, STUCK).status == 429


def test_a_reply_that_stops_partway_can_be_set_to_count(
    student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_count_partial_replies", True)
    ai.plan.clear()
    ai.will_stream(ending="refused")
    ai.will_stream("One thing. ", "Then", ending="refused")
    attempt = start(student)

    say(student, attempt, STUCK)
    assert left(student, attempt) == 15  # nothing arrived
    say(student, attempt, STUCK)
    assert left(student, attempt) == 14


def test_a_hint_without_a_reply_counts_as_a_partial_one(
    student: Person, ai: FakeProvider, chooser: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai.plan.clear()
    ai.will_stream(ending="refused")
    will_choose(chooser, "unlock_hint")
    attempt = start(student)

    assert say(student, attempt, STUCK).ending == "error"
    assert left(student, attempt) == 15
    monkeypatch.setattr(settings, "tutor_count_partial_replies", True)
    assert left(student, attempt) == 14


def test_a_reply_lost_in_a_crash_does_not_use_one_up(
    student: Person, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    attempt, other = start(student), start(student, SINGLE_CODE)
    say(student, attempt, STUCK)
    with connect(database) as connection:  # what a crash leaves behind
        connection.execute("UPDATE tutor_turns SET status = 'writing', reply = ''")
    assert say(student, other, STUCK).status == 429  # it may still arrive

    with connect(database) as connection:
        connection.execute("UPDATE tutor_turns SET created_at = created_at - interval '1 hour'")
    assert say(student, other, STUCK).status == 200


def test_the_limit_holds_when_messages_arrive_at_once(
    student: Person, ai: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each goes to its own conversation, so nothing else makes them wait for each other."""
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    ai.plan.clear()
    ai.will_stream(QUESTION, pause=0.5)
    attempts = [start(student, code) for code in (NUMERIC_CODE, SINGLE_CODE, MULTI_CODE)]
    with connect(database) as connection:  # saving takes a while, so that they overlap
        connection.execute(
            "CREATE FUNCTION wait() RETURNS trigger LANGUAGE plpgsql AS "
            "$$ BEGIN PERFORM pg_sleep(0.3); RETURN NEW; END $$"
        )
        connection.execute(
            "CREATE TRIGGER slow BEFORE INSERT ON tutor_turns FOR EACH ROW EXECUTE FUNCTION wait()"
        )
    with ThreadPoolExecutor() as pool:
        heard = list(pool.map(lambda attempt: say(student, attempt, STUCK), attempts))

    assert sorted(each.status for each in heard) == [200, 429, 429]
    assert len(ai.requests) == 1


def test_a_reply_being_written_already_counts(
    student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    ai.plan.clear()
    ai.will_stream(QUESTION, pause=0.5)
    attempt, other = start(student), start(student, SINGLE_CODE)
    with ThreadPoolExecutor() as pool:
        writing = pool.submit(say, student, attempt, STUCK)
        while not ai.requests:
            time.sleep(0.01)
        assert left(student, other) == 0
        assert say(student, other, STUCK).code == "daily_limit_reached"

    assert writing.result().ending == "done"


# After the limit


def test_studying_carries_on_after_the_limit(
    student: Person, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = start(student)
    use_up(database, student, attempt, 15)

    assert say(student, attempt, STUCK).status == 429
    assert read(student, attempt)["solve"] is None
    unlock_all(student, attempt)
    assert result(student, attempt, 5) == "wrong"
    assert solution(student, attempt).status_code == 200
    assert len(turns(student, attempt)) == 15


def test_hints_and_marking_do_not_count(student: Person) -> None:
    attempt = start(student)
    unlock(student, attempt, 1)
    result(student, attempt, 5)
    assert left(student, attempt) == 15


def test_a_refused_message_is_not_help(student: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 0)
    attempt = start(student)
    assert say(student, attempt, STUCK).status == 429
    result(student, attempt, 2.5)
    assert read(student, attempt)["solve"] == "independent"


def test_a_saved_reply_can_still_be_repeated(
    student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    attempt, request_id = start(student), str(uuid.uuid4())
    first = say(student, attempt, STUCK, request_id)

    assert say(student, attempt, STUCK, request_id).events == first.events
    assert len(ai.requests) == 1
    assert left(student, attempt) == 0


def test_a_failed_message_sent_again_needs_a_reply_to_be_left(
    student: Person, ai: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_replies_free", 1)
    ai.plan.clear()
    ai.will_stream(ending="refused")
    ai.will_stream(QUESTION)
    attempt, request_id = start(student), str(uuid.uuid4())
    say(student, attempt, STUCK, request_id)
    say(student, attempt, "Something else")

    assert say(student, attempt, STUCK, request_id).code == "daily_limit_reached"
    rows = query(database, "SELECT status FROM tutor_turns ORDER BY created_at")
    assert rows == [("failed",), ("done",)]
