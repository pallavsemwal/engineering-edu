"""Talking to the tutor about an Attempt. See docs/specs/eng-30-tutor-agent.md."""

import select
import socket
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from app.core.config import settings
from app.main import create_app
from tests.ai_providers import FakeProvider
from tests.conftest import StartApp
from tests.content.pack import (
    CONCEPT_FILE,
    FOLDER,
    NUMERIC,
    NUMERIC_FILE,
    PACK,
    SINGLE,
    SINGLE_FILE,
    import_content,
    query,
)
from tests.content.test_approval import CODE, approve_all
from tests.content.test_attempts import (
    MULTI_CODE,
    NUMERIC_CODE,
    SINGLE_CODE,
    days_pass,
    read,
    result,
    save_working,
    start,
)
from tests.content.test_hints import solution, unlock
from tests.databases import connect
from tests.people import Person, SignIn
from tests.pictures import SVG
from tests.test_logs import running_server
from tests.tutoring import (
    Heard,
    conversation,
    messages_to,
    read_events,
    say,
    sent_to,
    turns,
)

pytestmark = pytest.mark.usefixtures("free_concept")

STUCK = "I multiplied the whole force by the length."
QUESTION = "Which way does the force push?"


# Talking


def test_the_tutor_first_asks_how_the_student_approached_it(
    student: Person, ai: FakeProvider
) -> None:
    """The same line for everyone. It isn't written by the AI, so it doesn't count as help."""
    attempt = start(student)
    opened = conversation(student, attempt)

    assert "?" in opened["opening"]
    assert (opened["items"], opened["next"]) == ([], None)
    assert ai.requests == []
    result(student, attempt, 2.5)
    assert read(student, attempt)["solve"] == "independent"


@pytest.mark.parametrize("ai", ["gemini", "openai"], indirect=True)
def test_a_student_gets_a_reply(student: Person, ai: FakeProvider) -> None:
    ai.will_stream("Good start. Which way", " does the force push?")
    attempt = start(student)

    heard = say(student, attempt, STUCK)

    assert [name for name, _ in heard.events] == ["text", "text", "done"]
    assert heard.text == "Good start. Which way does the force push?"
    [turn] = turns(student, attempt)
    assert (heard.last["id"], heard.last["assisted"]) == (turn["id"], True)
    assert (turn["text"], turn["reply"], turn["status"]) == (STUCK, heard.text, "done")
    assert turn["sent_at"]


def test_the_conversation_goes_back_to_the_ai(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    say(student, attempt, STUCK)
    say(student, attempt, "Down")

    assert messages_to(ai) == [("user", STUCK), ("assistant", QUESTION), ("user", "Down")]
    assert conversation(student, attempt)["opening"] in sent_to(ai)


def test_only_the_latest_turns_go_back(
    student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_turns_remembered", 1)
    ai.will_stream(QUESTION)
    attempt = start(student)
    for text in ("one", "two", "three"):
        say(student, attempt, text)

    assert messages_to(ai) == [("user", "two"), ("assistant", QUESTION), ("user", "three")]


def test_the_conversation_carries_on_after_a_restart(
    student: Person, ai: FakeProvider, start_app: StartApp, database: str
) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    say(student, attempt, STUCK)

    restarted = Person(start_app(database_url=database), student.headers, student.id, student.email)

    assert [turn["reply"] for turn in turns(restarted, attempt)] == [QUESTION]
    say(restarted, attempt, "Down")
    assert messages_to(ai)[0] == ("user", STUCK)


def test_past_turns_come_in_pages_newest_first(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    for text in ("one", "two", "three"):
        say(student, attempt, text)

    first = conversation(student, attempt, limit=2)
    rest = conversation(student, attempt, limit=2, after=first["next"])

    assert [turn["text"] for turn in first["items"]] == ["three", "two"]
    assert ([turn["text"] for turn in rest["items"]], rest["next"]) == (["one"], None)


@pytest.mark.parametrize("text", ["", "  \n", "x" * 2001, "a\x00b"])
def test_a_message_that_cannot_be_used_is_refused(
    student: Person, ai: FakeProvider, text: str
) -> None:
    attempt = start(student)
    assert say(student, attempt, text).status == 422
    assert ai.requests == []


# Sending twice


def test_repeating_a_request_gives_the_saved_reply(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    ai.will_stream("Something else.")
    attempt, request_id = start(student), str(uuid.uuid4())

    first = say(student, attempt, STUCK, request_id)
    again = say(student, attempt, STUCK, request_id)

    assert (again.text, again.last) == (first.text, first.last)
    assert len(ai.requests) == 1
    assert say(student, attempt, "Something new", request_id).status == 409


def test_one_message_at_a_time(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION, pause=0.5)
    attempt = start(student)
    with ThreadPoolExecutor() as pool:
        heard = list(pool.map(lambda text: say(student, attempt, text), ("one", "two", "three")))

    assert sorted(each.status for each in heard) == [200, 409, 409]
    assert len(ai.requests) == 1
    assert say(student, attempt, "four").status == 200


def test_sending_too_fast_is_refused(
    student: Person, other_student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_messages_per_minute", 2)
    ai.will_stream(QUESTION)
    attempt = start(student)

    assert [say(student, attempt, "Why?").status for _ in range(3)] == [200, 200, 429]
    assert len(ai.requests) == 2
    assert say(other_student, start(other_student), "Why?").status == 200


# What counts as help


def test_any_reply_makes_the_solve_assisted(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    say(student, attempt, STUCK)
    result(student, attempt, 2.5)

    assert read(student, attempt)["solve"] == "assisted"


def test_talking_after_solving_changes_nothing(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    result(student, attempt, 2.5)

    assert say(student, attempt, "Why does that work?").last["assisted"] is False
    assert read(student, attempt)["solve"] == "independent"


def test_a_reply_and_an_answer_at_once_agree(student: Person, ai: FakeProvider) -> None:
    """Whichever comes first decides, and the student is told the same thing everywhere."""
    ai.will_stream(QUESTION)
    attempt = start(student)
    with ThreadPoolExecutor() as pool:
        heard = pool.submit(say, student, attempt, STUCK)
        pool.submit(result, student, attempt, 2.5).result()

    assisted = read(student, attempt)["solve"] == "assisted"
    assert heard.result().last["assisted"] is assisted


def test_talking_keeps_the_attempt_open(student: Person, ai: FakeProvider, database: str) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    days_pass(database, 20)
    say(student, attempt, STUCK)
    days_pass(database, 20)

    assert read(student, attempt)["status"] == "open"
    rows = query(database, "SELECT type, details FROM session_events ORDER BY id")
    assert [row[0] for row in rows] == ["attempt_started", "tutor_replied"]
    assert STUCK not in str(rows) and QUESTION not in str(rows)


def test_a_read_only_attempt_shows_the_conversation_but_adds_nothing(
    student: Person, ai: FakeProvider, database: str
) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    say(student, attempt, STUCK)
    days_pass(database, 31)

    assert say(student, attempt, "Down").status == 409
    assert len(turns(student, attempt)) == 1
    assert len(ai.requests) == 1


# What the AI is told


def test_the_ai_knows_the_question_and_the_students_work(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    save_working(student, attempt, "I wrote T = Fr")
    result(student, attempt, 5)
    result(student, attempt, 7)
    unlock(student, attempt, 1)
    say(student, attempt, STUCK)

    told = ai.requests[-1]["body"]["messages"][0]["content"]
    for known in (
        "Find the torque.",
        "Lever arm",  # the Concept
        "I wrote T = Fr",
        "If you pushed along the lever",  # the unlocked Hint
        "Uses cos where sin is needed",  # a Likely Mistake
    ):
        assert known in told
    [first_try] = [
        line for line in told.splitlines() if "Uses the full force" in line and "5" in line
    ]
    assert "wrong" in first_try  # code knows which mistake 5 is
    assert [line for line in told.splitlines() if "7" in line and "wrong" in line]


def test_the_ai_sees_the_options(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student, SINGLE_CODE)
    result(student, attempt, ["A"])
    say(student, attempt, STUCK)

    assert "1.50" in sent_to(ai)
    assert sent_to(ai).count("Uses the full force") == 2  # in the list, and for their answer


def test_the_ai_gets_the_description_of_a_picture(
    student: Person,
    author: Person,
    approver: Person,
    ai: FakeProvider,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only of the pictures the student can see, and never the file or its link."""
    monkeypatch.setattr(settings, "storage_folder", str(tmp_path / "images"))
    ai.will_stream(QUESTION)
    text = (
        SINGLE.replace("version: 1", "version: 2")
        .replace(
            "options:\n",
            "images:\n  - {file: lever.svg, alt: A force on a lever, placement: stem}\noptions:\n",
        )
        .replace("text: No\n", "text: No\n    image: {file: option.svg, alt: No push}\n")
        .replace("  - latex:", "  - image: {file: step.svg, alt: The angle is square}\n    latex:")
        .replace(
            "  nudge: |\n    If you pushed along the lever, would it turn?\n",
            "  nudge:\n    text: Try it.\n    image: {file: nudge.svg, alt: A push along it}\n",
        )
    )
    files: dict[str, str | bytes] = {CONCEPT_FILE: PACK[CONCEPT_FILE], SINGLE_FILE: text}
    for name in ("lever", "option", "step", "nudge"):
        files[f"{FOLDER}{name}.svg"] = SVG
    assert import_content(author, files)["status"] == "imported"
    approve_all(approver)
    attempt = start(student, SINGLE_CODE)

    say(student, attempt, STUCK)
    for known in ("A force on a lever", "No push"):
        assert known in sent_to(ai)
    for hidden in ("A push along it", "The angle is square", ".svg"):
        assert hidden not in sent_to(ai)
    unlock(student, attempt, 1)
    say(student, attempt, STUCK)
    assert "A push along it" in sent_to(ai)
    assert ".svg" not in sent_to(ai)


def test_the_ai_never_gets_anything_locked_or_personal(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(QUESTION)
    for problem in (NUMERIC_CODE, SINGLE_CODE, MULTI_CODE):
        attempt = start(student, problem)
        unlock(student, attempt, 1)
        say(student, attempt, STUCK)
        for secret in (
            *("2.5", "turns the lever"),  # the answer and solution
            *("Only the perpendicular", "Work out", "Multiply the"),  # locked Hints
            *("Which part of the force", "Push a door"),  # feedback and other explanations
            *("Asha", student.email, student.id, attempt.rsplit("/", 1)[1]),
        ):
            assert secret not in sent_to(ai), (problem, secret)


@pytest.mark.parametrize(
    ("original", "changes"),
    [
        (NUMERIC, {"value: 2.5": "value: 3.5", "wrong_answer: 5": "wrong_answer: 8"}),
        (SINGLE, {"keys: [D]": "keys: [B]", "wrong_answer: A": "wrong_answer: C"}),
    ],
)
def test_the_ai_is_told_the_same_whatever_the_answer_is(
    student: Person,
    author: Person,
    approver: Person,
    ai: FakeProvider,
    original: str,
    changes: dict[str, str],
) -> None:
    """Two Problems that differ only in what is locked must look the same to the AI."""
    ai.will_stream(QUESTION)
    code = original.split("\n", 1)[0].removeprefix("id: ")
    twin = original.replace(code, "PHY-TST-TORQUE_LEVER-0009")
    for old, new in (changes | {"Multiply the": "Times the", "turns the lever": "acts"}).items():
        assert old in twin
        twin = twin.replace(old, new)
    file = f"{NUMERIC_FILE[:-9]}0009.yaml"
    import_content(author, {CONCEPT_FILE: PACK[CONCEPT_FILE], file: twin})
    approve_all(approver)

    say(student, start(student, code), STUCK)
    say(student, start(student, "PHY-TST-TORQUE_LEVER-0009"), STUCK)

    assert ai.requests[0]["body"] == ai.requests[1]["body"]


def test_once_the_solution_is_unlocked_the_ai_may_explain_it(
    student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "solution_needs_hints", 0)
    ai.will_stream("The torque is 2.5 N m.")
    attempt = start(student)
    result(student, attempt, 5)
    assert solution(student, attempt).status_code == 200

    assert say(student, attempt, "Explain it").text == "The torque is 2.5 N m."
    assert "part turns the lever" in sent_to(ai)


# When something goes wrong


def check_failed_before_helping(student: Person, attempt: str, heard: Heard) -> None:
    """The student is told, nothing counts as help, and the approved Hints still work."""
    assert ([name for name, _ in heard.events], heard.status) == (["error"], 200)
    assert "Hint" in heard.last["message"]
    assert "provider" not in heard.last["message"]
    [turn] = turns(student, attempt)
    assert (turn["status"], turn["reply"]) == ("failed", "")
    result(student, attempt, 2.5)
    assert read(student, attempt)["solve"] == "independent"


def test_the_ai_is_down(student: Person, ai: FakeProvider) -> None:
    ai.will_fail(503)
    attempt = start(student)
    check_failed_before_helping(student, attempt, say(student, attempt, STUCK))


def test_the_ai_refuses_the_message(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(ending="refused")
    attempt = start(student)
    check_failed_before_helping(student, attempt, say(student, attempt, STUCK))


def test_the_ai_stops_inside_the_first_sentence(student: Person, ai: FakeProvider) -> None:
    ai.will_stream("Which way does", ending="broken_off")
    attempt = start(student)
    check_failed_before_helping(student, attempt, say(student, attempt, STUCK))


def test_the_ai_takes_too_long(
    student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "tutor_reply_seconds", 0.3)
    ai.will_hang(3)
    attempt = start(student)
    started = time.monotonic()
    heard = say(student, attempt, STUCK)

    assert time.monotonic() - started < 2
    check_failed_before_helping(student, attempt, heard)


def test_the_ai_stops_after_the_first_sentence(student: Person, ai: FakeProvider) -> None:
    """The student keeps what they saw, and it counts as help."""
    ai.will_stream("Think of a door. Which", " way", ending="broken_off")
    attempt, request_id = start(student), str(uuid.uuid4())

    heard = say(student, attempt, STUCK, request_id)
    assert [name for name, _ in heard.events] == ["text", "error"]
    assert heard.text.strip() == "Think of a door."
    again = say(student, attempt, STUCK, request_id)
    assert (again.text, again.ending, len(ai.requests)) == (heard.text, "error", 1)

    [turn] = turns(student, attempt)
    assert (turn["status"], turn["reply"]) == ("failed", heard.text)
    result(student, attempt, 2.5)
    assert read(student, attempt)["solve"] == "assisted"


def test_a_failed_message_can_be_sent_again(student: Person, ai: FakeProvider) -> None:
    ai.will_stream(ending="refused")
    ai.will_stream(QUESTION)
    attempt, request_id = start(student), str(uuid.uuid4())

    assert say(student, attempt, STUCK, request_id).ending == "error"
    assert say(student, attempt, STUCK, request_id).text == QUESTION

    assert [turn["status"] for turn in turns(student, attempt)] == ["done"]
    assert messages_to(ai) == [("user", STUCK)]


def test_a_failed_message_without_a_reply_is_not_remembered(
    student: Person, ai: FakeProvider
) -> None:
    """Some providers refuse two student messages in a row."""
    ai.will_stream(ending="refused")
    ai.will_stream(QUESTION)
    attempt = start(student)
    say(student, attempt, "one")
    say(student, attempt, "two")

    assert messages_to(ai) == [("user", "two")]


def test_a_reply_lost_in_a_crash_does_not_block_the_student(
    student: Person, ai: FakeProvider, database: str
) -> None:
    ai.will_stream(QUESTION)
    attempt, request_id = start(student), str(uuid.uuid4())
    say(student, attempt, STUCK, request_id)
    with connect(database) as connection:  # what a crash leaves behind
        connection.execute("UPDATE tutor_turns SET status = 'writing', reply = ''")
    assert say(student, attempt, STUCK, request_id).status == 409
    assert say(student, attempt, "Hello?").status == 409

    with connect(database) as connection:
        connection.execute("UPDATE tutor_turns SET created_at = created_at - interval '1 hour'")

    assert turns(student, attempt)[0]["status"] == "failed"
    assert say(student, attempt, "Hello?").text == QUESTION
    assert say(student, attempt, STUCK, request_id).text == QUESTION


# While the AI is writing, on a real server


@contextmanager
def real_server() -> Iterator[tuple[httpx.Client, FastAPI]]:
    """The test client only hands over finished replies, so use the web server itself."""
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_config=None))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
            yield client, app
    finally:
        server.should_exit = True
        thread.join()


def test_the_reply_arrives_as_it_is_written_without_holding_a_connection(
    student: Person, ai: FakeProvider
) -> None:
    """Otherwise about 15 waiting students would use up every database connection."""
    ai.will_stream("Think of a door. ", "Which way does it swing?", pause=1)
    attempt = start(student)
    body = {"request_id": str(uuid.uuid4()), "text": STUCK}
    address = f"{attempt}/tutor/messages"
    with (
        real_server() as (client, app),
        client.stream("POST", address, headers=student.headers, json=body) as response,
    ):
        assert response.headers["content-type"].startswith("text/event-stream")
        received = ""
        for piece in response.iter_text():
            if not received:
                first, in_use = time.monotonic(), app.state.engine.pool.checkedout()
            received += piece
        waited = time.monotonic() - first

    assert read_events(received)[-1][0] == "done"
    assert waited > 0.5
    assert in_use == 0


def test_the_reply_is_finished_and_saved_if_the_student_leaves(
    student: Person, ai: FakeProvider
) -> None:
    ai.will_stream("Think of a door. ", "Which way does it swing?", pause=0.5)
    attempt = start(student)
    body = {"request_id": str(uuid.uuid4()), "text": STUCK}
    with real_server() as (client, _):
        address = f"{attempt}/tutor/messages"
        with client.stream("POST", address, headers=student.headers, json=body) as response:
            next(response.iter_text())
        assert turns(student, attempt)[0]["status"] == "writing"
        deadline = time.monotonic() + 5
        while turns(student, attempt)[0]["status"] == "writing" and time.monotonic() < deadline:
            time.sleep(0.05)

    [turn] = turns(student, attempt)
    assert (turn["status"], turn["reply"]) == ("done", "Think of a door. Which way does it swing?")


def test_a_restart_in_the_middle_of_a_reply_does_not_block_the_student(
    student: Person, ai: FakeProvider
) -> None:
    ai.will_stream("Think of a door. ", "Which way does it swing?", pause=3)
    ai.will_stream(QUESTION)
    attempt = start(student)
    body = {"request_id": str(uuid.uuid4()), "text": STUCK}
    with real_server() as (client, _):
        address = f"{attempt}/tutor/messages"
        with client.stream("POST", address, headers=student.headers, json=body) as response:
            next(response.iter_text())

    [turn] = turns(student, attempt)
    assert turn["status"] == "failed"
    assert turn["reply"].startswith("Think of a door. ")
    assert say(student, attempt, "Hello?").text == QUESTION


# Privacy


def test_nobody_else_can_read_or_join_the_conversation(
    student: Person, other_student: Person, approver: Person, person: SignIn, ai: FakeProvider
) -> None:
    ai.will_stream(QUESTION)
    attempt = start(student)
    say(student, attempt, STUCK)
    no_consent = person("Riya", age=16)

    for someone, expected in ((other_student, 404), (approver, 403), (no_consent, 403)):
        shown = someone.call("GET", f"{attempt}/tutor/messages")
        assert (shown.status_code, say(someone, attempt, "Hi").status) == (expected, expected)
        assert STUCK not in shown.text
    address = f"{attempt}/tutor/messages"
    assert student.client.get(address).status_code == 401
    assert len(ai.requests) == 1


def test_a_locked_concept_has_no_tutor(student: Person, approver: Person, ai: FakeProvider) -> None:
    attempt = start(student)
    approver.call("PUT", f"/v1/staff/concepts/{CODE}/free", json={"free": False})

    assert say(student, attempt, STUCK).status == 402
    assert ai.requests == []


def test_nothing_reaches_the_logs_or_langsmith(
    student: Person, ai: FakeProvider, database: str, closed_port: int, tmp_path: Path
) -> None:
    """LangGraph sends whole conversations to LangSmith, outside India, if a variable is set."""
    ai.will_stream("Think of a door. Which", ending="broken_off")
    attempt, log_path = start(student), tmp_path / "server.log"
    with socket.create_server(("127.0.0.1", 0)) as langsmith:
        address = f"http://127.0.0.1:{langsmith.getsockname()[1]}"
        environment = {
            "PROVEIT_LLM_TUTOR__PROVIDER": "openai",
            "PROVEIT_LLM_TUTOR__MODEL": "small",
            "PROVEIT_LLM_TUTOR__BASE_URL": ai.base_url,
            "LANGSMITH_TRACING": "true",
            "LANGCHAIN_TRACING_V2": "true",
            "LANGSMITH_ENDPOINT": address,
            "LANGSMITH_API_KEY": "made-up",
        }
        with running_server(closed_port, log_path, environment) as client:
            response = client.post(
                f"{attempt}/tutor/messages",
                headers=student.headers,
                json={"request_id": str(uuid.uuid4()), "text": STUCK},
            )
            assert "Think of a door." in response.text
            called, _, _ = select.select([langsmith], [], [], 2)

    assert called == []
    logs = log_path.read_text()
    assert "llm request" in logs  # guard against passing because nothing was logged
    for private in (STUCK, "Think of a door", student.email):
        assert private not in logs
