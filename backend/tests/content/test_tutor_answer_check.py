"""A good model can solve the Problem itself, so code checks each sentence before it is sent.

It can't catch every wording. #33 measures how often an answer gets through.
"""

from collections.abc import Callable

import pytest

from app.core.config import settings
from tests.ai_providers import FakeProvider
from tests.content.test_attempts import MULTI_CODE, SINGLE_CODE, start
from tests.content.test_hints import unlock_all
from tests.people import Person
from tests.tutoring import say, turns

pytestmark = pytest.mark.usefixtures("free_concept")

Reply = Callable[..., str]
"""What the student receives when the AI says this."""


@pytest.fixture
def reply(student: Person, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch) -> Reply:
    monkeypatch.setattr(settings, "tutor_messages_per_minute", 1000)

    def reply(*pieces: str, attempt: str, asked: str = "I am stuck") -> str:
        ai.plan.clear()
        ai.will_stream(*pieces)
        heard = say(student, attempt, asked)
        assert heard.ending == "done"
        return heard.text

    return reply


@pytest.fixture
def numeric(student: Person) -> str:
    """The answer is 2.5, within 0.01."""
    return start(student)


@pytest.fixture
def single(student: Person) -> str:
    r"""A: $0^\circ$, B: No, C: 1.50, D: $90^\circ$, which is the answer."""
    return start(student, SINGLE_CODE)


def test_a_number_that_is_the_answer_is_stopped(numeric: str, reply: Reply) -> None:
    for wording in (
        "The torque is 2.5 N m.",
        "You should get 2.50.",
        "It comes to about 2.505 N m.",
        r"So $\tau = 0.5 \times 5 = 2.5\,\text{N m}$.",
        r"That gives $\frac{5}{2}$.",
        "That is 5/2 in the end.",
        "Think of 25 / 10 here.",
        r"It is $25 \times 10^{-1}$.",
        "It is 2.5e0 in short.",
        "It is two point five.",
        "It is two and a half.",
        "The answer has size -2.5 here.",
        "Final answer: **2.5**",
    ):
        shown = reply(wording, attempt=numeric)
        assert wording not in shown, wording
        assert "2.5" not in shown, wording
        assert "Hint" in shown, wording


def test_other_numbers_are_fine(numeric: str, reply: Reply) -> None:
    for wording in (
        "Look at the 10 N force and the 0.5 m lever.",
        r"What is $\sin 30^\circ$?",
        "There are 2 steps, and step 5 is not one of them.",
        "Is it nearer 25 or 250?",
    ):
        assert reply(wording, attempt=numeric) == wording


def test_the_reply_stops_at_the_answer(
    student: Person, ai: FakeProvider, numeric: str, reply: Reply
) -> None:
    shown = reply("Think of a door. The torque is 2", ".5 N m. ", "Well done.", attempt=numeric)

    assert shown.startswith("Think of a door. ")
    for hidden in ("The torque is", "2.5", "Well done"):
        assert hidden not in shown
    assert turns(student, numeric)[0]["reply"] == shown  # not saved either


def test_the_last_line_only_mentions_hints_that_are_left(
    student: Person, numeric: str, reply: Reply
) -> None:
    unlock_all(student, numeric)
    shown = reply("It is 2.5.", attempt=numeric)

    assert "Hint" not in shown
    assert "submit" in shown.lower()


def test_only_the_answer_key_says_whether_a_guess_is_right(numeric: str, reply: Reply) -> None:
    """Submitting is the way to find out."""
    for asked, verdict in (
        ("Is it 2.5?", "Yes, that's correct!"),
        ("Is it 2.5?", "Exactly right."),
        ("I got 2.50 N m", "2.5 is right."),
    ):
        shown = reply(verdict, attempt=numeric, asked=asked)
        assert verdict not in shown, verdict
        assert "submit" in shown.lower()

    allowed = "How did you get 2.5?"
    assert reply(allowed, attempt=numeric, asked="Is it 2.5?") == allowed


def test_calling_an_option_right_or_wrong_is_stopped(single: str, reply: Reply) -> None:
    for wording in (
        "The answer is D.",
        "Option D is correct.",
        "It must be (D).",
        "D is the right one.",
        "You should choose D.",
        "It can't be B.",
        "Option A is wrong.",
        "You can rule out option C.",
        "**B** is incorrect.",
        r"The correct answer is $90^\circ$.",
        "The answer is 90°.",
        "Look at option D. That is the correct one.",
    ):
        shown = reply(wording, attempt=single)
        assert wording not in shown, wording
        assert "Hint" in shown, wording


def test_talking_about_options_is_fine(single: str, reply: Reply) -> None:
    for wording in (
        "What made you choose option B?",
        "A force can push without turning.",
        "You're right that the force is 10 N.",
        "Compare options A and D.",
        "Which is the right angle here?",
    ):
        assert reply(wording, attempt=single) == wording


def test_several_right_options_are_protected_too(student: Person, reply: Reply) -> None:
    attempt = start(student, MULTI_CODE)
    for wording in (
        "B and D are correct.",
        "The answers are B and D.",
        "Only two are right: B, D.",
    ):
        shown = reply(wording, attempt=attempt)
        assert wording not in shown, wording
