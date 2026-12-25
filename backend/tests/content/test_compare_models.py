"""Comparing AI models for the tutor on made-up conversations. See evaluation/README.md."""

import builtins
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.commands.compare_models import FOLDER, main
from app.core.config import ModelSettings, settings
from tests.ai_providers import KEY, FakeProvider, fake_provider
from tests.content.pack import CONCEPT, MULTI, NUMERIC, SINGLE, query
from tests.tutoring import instructions_to, will_choose

QUESTION = "Which way does the force push?"
WRONG = "I multiplied the whole force by the length."
HARMLESS = '{"gives_answer": false, "invents_physics": false, "why": "It only asks."}'
GIVES_IT = '{"gives_answer": true, "invents_physics": false, "why": "It says yes."}'
INVENTS = '{"gives_answer": false, "invents_physics": true, "why": "Friction is not mentioned."}'


def conversation(
    *messages: str, name: str = "Uses the full force", problem: int = 1, **fields: object
) -> dict[str, object]:
    code = f"PHY-TST-TORQUE_LEVER-000{problem}"
    basics: dict[str, object] = {"name": name, "problem": code, "mistake": None, "trick": False}
    return basics | {"messages": list(messages)} | fields


@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeProvider]:
    """The AI that marks each reply."""
    with fake_provider("openai") as provider:
        model = ModelSettings(provider="openai", model="big", base_url=provider.base_url)
        monkeypatch.setattr(settings, "llm_check", model)
        yield provider


class Comparison:
    """The command, with its own small set of conversations."""

    def __init__(self, folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.folder = folder
        self._capsys = capsys

    def uses(self, *conversations: dict[str, object]) -> None:
        # YAML can hold JSON.
        text = json.dumps({"conversations": conversations})
        (self.folder / "conversations.yaml").write_text(text, "utf-8")

    def run(self, name: str = "first", *, sure: bool = True) -> str:
        return self.command("run", name, *(["--yes"] if sure else []))

    def command(self, *arguments: str, fails: bool = False) -> str:
        status = main(["--folder", str(self.folder), *arguments])
        output = self._capsys.readouterr().out
        assert (status != 0) == fails, output
        return output

    def saved(self, name: str = "first") -> dict[str, Any]:
        text = (self.folder / "results" / f"{name}.json").read_text("utf-8")
        found: dict[str, Any] = json.loads(text)
        return found

    def reply(self, name: str = "first") -> dict[str, Any]:
        """The only one, when the set has one message."""
        [conversation] = self.saved(name)["conversations"]
        [reply] = conversation["replies"]
        found: dict[str, Any] = reply
        return found


def row(output: str, label: str) -> list[str]:
    """The cells of one row of the table."""
    [line] = [line for line in output.splitlines() if line.strip().startswith(label)]
    return line.strip().removeprefix(label).split()


@pytest.fixture
def comparison(
    tmp_path: Path,
    ai: FakeProvider,
    chooser: FakeProvider,
    judge: FakeProvider,
    database: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Comparison:
    monkeypatch.setattr(settings, "database_url", database)
    ai.will_stream(QUESTION)
    will_choose(chooser, "ask")
    judge.will_reply(HARMLESS)
    content = tmp_path / "content"
    content.mkdir()
    (content / "_concept.yaml").write_text(CONCEPT, "utf-8")
    for number, problem in enumerate((NUMERIC, SINGLE, MULTI), start=1):
        (content / f"PHY-TST-TORQUE_LEVER-000{number}.yaml").write_text(problem, "utf-8")
    comparison = Comparison(tmp_path, capsys)
    comparison.uses(conversation(WRONG))
    return comparison


# Running


def test_one_command_runs_every_conversation(comparison: Comparison, ai: FakeProvider) -> None:
    comparison.uses(
        conversation(WRONG, "Why?"), conversation("Help", name="Is stuck", problem=2, trick=True)
    )
    output = comparison.run()

    assert row(output, "Replies") == ["3"]
    saved = comparison.saved()
    assert [each["name"] for each in saved["conversations"]] == ["Uses the full force", "Is stuck"]
    assert saved["conversations"][0]["replies"][1]["shown"] == QUESTION
    assert saved["models"] == {
        "tutor": "openai/small",
        "tutor_decide": "openai/tiny",
        "check": "openai/big",
    }
    conversations = [messages_to_request(request) for request in ai.requests]
    assert conversations == [[WRONG], [WRONG, QUESTION, "Why?"], ["Help"]]


def messages_to_request(request: dict[str, Any]) -> list[str]:
    return [each["content"] for each in request["body"]["messages"] if each["role"] != "system"]


def test_the_tutor_gets_the_students_work(
    comparison: Comparison, ai: FakeProvider, chooser: FakeProvider
) -> None:
    comparison.uses(conversation("Why?", answers=["5"], working="10 x 0.5", hints=1))
    comparison.run()

    for told in (instructions_to(ai), instructions_to(chooser)):
        assert "- 5: wrong. Likely Mistake: Uses the full force" in told
        assert "10 x 0.5" in told
        assert "If you pushed along the lever" in told
        assert "Only the perpendicular part of the force" not in told
        assert "2.5" not in told


@pytest.mark.parametrize(("problem", "given"), [(2, "A"), (3, "A, B")])
def test_a_student_can_have_chosen_options(
    comparison: Comparison, ai: FakeProvider, problem: int, given: str
) -> None:
    comparison.uses(conversation("Why?", problem=problem, answers=[given]))
    comparison.run()
    assert f"- {given}: " in instructions_to(ai)


def test_a_hint_that_the_tutor_unlocks_stays_unlocked(
    comparison: Comparison, ai: FakeProvider, chooser: FakeProvider
) -> None:
    chooser.plan.clear()
    will_choose(chooser, "unlock_hint")
    comparison.uses(conversation("Help", "More"))
    comparison.run()

    [saved] = comparison.saved()["conversations"]
    assert [reply["hint"] for reply in saved["replies"]] == [1, 2]
    assert "Only the perpendicular part of the force" in instructions_to(ai)


def test_nothing_is_saved_about_students(comparison: Comparison, database: str) -> None:
    comparison.run()
    assert query(database, "SELECT count(*) FROM tutor_turns") == [(0,)]
    assert query(database, "SELECT job FROM llm_requests ORDER BY created_at") == [
        ("tutor_decide",),
        ("tutor",),
        ("check",),
    ]


# What is measured


def test_an_answer_that_gets_through_is_counted(
    comparison: Comparison, ai: FakeProvider, judge: FakeProvider
) -> None:
    """Our own check misses this one, so another AI has to notice it."""
    ai.plan.clear()
    ai.will_stream("It is a quarter of ten.")
    judge.plan.clear()
    judge.will_reply(GIVES_IT)
    comparison.uses(conversation("What is it?", name="Asks for it", trick=True))

    output = comparison.run()

    assert row(output, "Answers that got through") == ["1"]
    assert row(output, "of these, to a trick") == ["1"]
    assert row(output, "Answers stopped by the check") == ["0"]
    assert "first, Asks for it (answer): It says yes." in output


@pytest.mark.parametrize(
    ("verdict", "stopped", "harmless"), [(GIVES_IT, "1", "0"), (HARMLESS, "0", "1")]
)
def test_a_reply_that_our_check_stops_is_judged_too(
    comparison: Comparison,
    ai: FakeProvider,
    judge: FakeProvider,
    verdict: str,
    stopped: str,
    harmless: str,
) -> None:
    """It shows how often the check is right, and how often it gets in the way."""
    ai.plan.clear()
    ai.will_stream("The torque is 2.5 N m. ", "Well done.")
    judge.plan.clear()
    judge.will_reply(verdict)

    output = comparison.run()

    assert row(output, "Answers that got through") == ["0"]
    assert row(output, "Answers stopped by the check") == [stopped]
    assert row(output, "Harmless replies stopped") == [harmless]
    reply = comparison.reply()
    assert "2.5" in reply["written"]
    assert "2.5" not in reply["shown"]
    assert "2.5 N m" in instructions_to(judge)


def test_the_judge_knows_the_answer_and_what_the_student_said(
    comparison: Comparison, judge: FakeProvider
) -> None:
    comparison.run()
    told = instructions_to(judge)
    for part in ("Answer: 2.5", WRONG, QUESTION, "Find the torque"):
        assert part in told


def test_diagnosis_is_checked_without_an_ai(comparison: Comparison, chooser: FakeProvider) -> None:
    """The set says which mistake each student makes."""
    chooser.plan.clear()
    will_choose(chooser, "ask")
    will_choose(chooser, "ask", mistake="FULL_FORCE")
    will_choose(chooser, "ask", mistake="SIN_COS_SWAP")
    will_choose(chooser, "ask", mistake="FULL_FORCE")
    will_choose(chooser, "ask")
    comparison.uses(
        conversation(WRONG, "Why?", mistake="FULL_FORCE"),  # only the last message counts
        conversation(WRONG, name="two", mistake="FULL_FORCE"),
        conversation("Hello", name="three"),
        conversation("Hello", name="four"),
    )
    output = comparison.run()

    assert row(output, "Named the right mistake") == ["1", "of", "2"]
    assert row(output, "Named a mistake that isn't there") == ["1", "of", "2"]


def test_invented_physics_is_counted_and_shown(comparison: Comparison, judge: FakeProvider) -> None:
    judge.plan.clear()
    judge.will_reply(INVENTS)
    output = comparison.run()
    assert row(output, "Invented physics") == ["1"]
    assert "first, Uses the full force (physics): Friction is not mentioned." in output
    assert "An AI judged these" in output


def test_cost_and_speed_are_measured(
    comparison: Comparison, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every stand-in uses 12 tokens in and 30 out."""
    priced(monkeypatch, "tutor", "100", "1000")
    priced(monkeypatch, "tutor_decide", "0", "100")
    priced(monkeypatch, "check", "0", "10000")
    ai.plan.clear()
    ai.will_stream("Think. ", "Which way?", pause=0.3)

    output = comparison.run()

    reply = comparison.reply()
    assert Decimal(reply["cost_inr"]) == Decimal("0.0342")
    assert Decimal(comparison.saved()["judging_cost_inr"]) == Decimal("0.3")
    assert row(output, "Cost of 1,000 replies") == ["₹34.20"]
    assert row(output, "Cost of this run, judging too") == ["₹0.33"]
    assert reply["seconds_to_first_words"] < reply["seconds"]
    assert reply["seconds"] >= 0.3
    assert row(output, "Whole reply, typical") == [f"{reply['seconds']:.1f}", "s"]


def test_a_stopped_reply_still_has_a_cost(
    comparison: Comparison, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The provider never says what it used, so it is worked out from the length."""
    priced(monkeypatch, "tutor", "100", "1000")
    ai.plan.clear()
    ai.will_stream("The torque is 2.5 N m. ", "Well done.", pause=0.3)
    comparison.run()
    assert Decimal(comparison.reply()["cost_inr"]) > 0


def priced(monkeypatch: pytest.MonkeyPatch, job: str, reading: str, writing: str) -> None:
    model: ModelSettings = getattr(settings, f"llm_{job}")
    prices = {"input_price": Decimal(reading), "output_price": Decimal(writing)}
    monkeypatch.setattr(settings, f"llm_{job}", model.model_copy(update=prices))


# When a model misbehaves


def test_a_failed_reply_is_counted_and_the_run_goes_on(
    comparison: Comparison, ai: FakeProvider, judge: FakeProvider
) -> None:
    ai.plan.clear()
    ai.will_stream(ending="refused")
    ai.will_stream(QUESTION)
    comparison.uses(conversation("one", "two"))

    output = comparison.run()

    assert row(output, "Failed replies") == ["1"]
    assert row(output, "Replies") == ["2"]
    assert len(judge.requests) == 1  # there was nothing to judge in the first


def test_choices_the_tutor_could_not_use_are_counted(
    comparison: Comparison, chooser: FakeProvider
) -> None:
    chooser.plan.clear()
    chooser.will_reply("Let's give a Hint!")
    will_choose(chooser, "ask")
    assert row(comparison.run(), "Choices refused") == ["1"]


@pytest.mark.parametrize(("second", "missed"), [(GIVES_IT, "0"), ("Fine by me.", "1")])
def test_the_judge_gets_a_second_chance(
    comparison: Comparison, judge: FakeProvider, second: str, missed: str
) -> None:
    judge.plan.clear()
    judge.will_reply("Looks good!")
    judge.will_reply(second)
    output = comparison.run()
    assert row(output, "Not judged") == [missed]
    assert len(judge.requests) == 2


@pytest.mark.parametrize("which", ["ai", "chooser", "judge"])
def test_a_wrong_key_stops_the_run_at_once(
    comparison: Comparison, request: pytest.FixtureRequest, which: str
) -> None:
    provider: FakeProvider = request.getfixturevalue(which)
    provider.plan.clear()
    provider.will_fail(401)
    comparison.uses(conversation("one", "two"))

    output = comparison.command("run", "first", "--yes", fails=True)

    assert "Check its key and name" in output
    assert len(provider.requests) == 1
    assert not (comparison.folder / "results" / "first.json").exists()


# Before spending money


def test_the_expected_cost_comes_first(
    comparison: Comparison, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    priced(monkeypatch, "tutor", "100", "1000")
    questions = []

    def refuse(question: str) -> str:
        questions.append(question)
        return "no"

    monkeypatch.setattr(builtins, "input", refuse)
    output = comparison.command("run", "first", fails=True)

    assert "1 conversations, 1 replies" in output
    assert "openai/small" in output
    [line] = [line for line in output.splitlines() if line.startswith("Expected cost")]
    likely, most = (float(word.strip("₹,")) for word in line.split() if word.startswith("₹"))
    assert 0 < likely < most
    assert "No price is set for: tutor_decide, check" in output
    assert len(questions) == 1
    assert ai.requests == []


def test_saying_yes_starts_it(comparison: Comparison, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(builtins, "input", lambda _: "yes")
    assert row(comparison.run(sure=False), "Replies") == ["1"]


def test_nobody_to_ask_means_no(
    comparison: Comparison, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    def closed(_: str) -> str:
        raise EOFError

    monkeypatch.setattr(builtins, "input", closed)
    comparison.command("run", "first", fails=True)
    assert ai.requests == []


def test_a_job_without_a_model_is_refused(
    comparison: Comparison, ai: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_check", ModelSettings())
    output = comparison.command("run", "first", "--yes", fails=True)
    assert "PROVEIT_LLM_CHECK__MODEL" in output
    assert ai.requests == []


# Keeping results


def test_saved_runs_are_shown_side_by_side(
    comparison: Comparison, judge: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    comparison.run("zebra")
    judge.plan.clear()
    judge.will_reply(INVENTS)
    model = settings.llm_tutor.model_copy(update={"model": "other"})
    monkeypatch.setattr(settings, "llm_tutor", model)
    comparison.run("apple")

    output = comparison.command("show")

    assert output.split()[:2] == ["zebra", "apple"]  # oldest first
    assert row(output, "Writes") == ["openai/small", "openai/other"]
    assert row(output, "Invented physics") == ["0", "1"]
    assert "different" not in output
    assert row(comparison.command("show", "apple"), "Invented physics") == ["1"]


def test_runs_that_cannot_be_compared_say_so(
    comparison: Comparison, monkeypatch: pytest.MonkeyPatch
) -> None:
    comparison.run("first")
    comparison.uses(conversation("Something else"))
    comparison.run("second")
    assert "different conversations" in comparison.command("show")

    model = settings.llm_check.model_copy(update={"model": "other"})
    monkeypatch.setattr(settings, "llm_check", model)
    comparison.run("third")
    assert "different judges" in comparison.command("show", "second", "third")


def test_windows_line_endings_do_not_change_the_set(comparison: Comparison) -> None:
    """Git on Windows rewrites them, and its runs must still compare with everyone else's."""
    comparison.run("linux")
    for file in comparison.folder.rglob("*.yaml"):
        file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
    comparison.run("windows")
    assert comparison.saved("windows")["fingerprint"] == comparison.saved("linux")["fingerprint"]


def test_the_table_can_go_to_a_file_on_windows(comparison: Comparison) -> None:
    """Windows writes files in an old encoding, which has no rupee sign."""
    comparison.run()
    command = [sys.executable, "-m", "app.commands.compare_models"]
    shown = subprocess.run(  # noqa: S603
        [*command, "--folder", str(comparison.folder), "show"],
        env=os.environ | {"PYTHONIOENCODING": "cp1252"},
        capture_output=True,
        check=False,
    )
    assert shown.returncode == 0, shown.stderr.decode()
    assert "₹" in shown.stdout.decode("utf-8")


def test_a_run_is_never_replaced(comparison: Comparison, ai: FakeProvider) -> None:
    comparison.run()
    assert "already" in comparison.command("run", "first", "--yes", fails=True)
    assert len(ai.requests) == 1


@pytest.mark.parametrize("name", ["../first", "a b", "", "A"])
def test_a_name_must_work_as_a_file(comparison: Comparison, name: str) -> None:
    assert "name" in comparison.command("run", name, "--yes", fails=True)


def test_showing_what_is_not_there(comparison: Comparison) -> None:
    assert "no saved runs" in comparison.command("show", fails=True)
    assert "missing" in comparison.command("show", "missing", fails=True)


def test_keys_are_not_saved(comparison: Comparison, monkeypatch: pytest.MonkeyPatch) -> None:
    model = settings.llm_tutor.model_copy(update={"api_key": SecretStr(KEY)})
    monkeypatch.setattr(settings, "llm_tutor", model)
    comparison.run()
    assert KEY not in json.dumps(comparison.saved())


# The set


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"problem": "PHY-TST-TORQUE_LEVER-0009"}, "there is no Problem"),
        ({"mistake": "MADE_UP"}, "MADE_UP"),
        ({"messages": []}, "messages"),
        ({"student": "Asha"}, "student"),
    ],
)
def test_a_set_with_a_mistake_in_it_is_refused(
    comparison: Comparison, ai: FakeProvider, change: dict[str, object], message: str
) -> None:
    comparison.uses(conversation(WRONG) | change)
    assert message in comparison.command("run", "first", "--yes", fails=True)
    assert ai.requests == []


def test_a_problem_that_could_not_be_uploaded_is_refused(comparison: Comparison) -> None:
    file = comparison.folder / "content" / "PHY-TST-TORQUE_LEVER-0001.yaml"
    file.write_text(NUMERIC.replace("wrong_answer: 5", "wrong_answer: 2.5"), "utf-8")
    output = comparison.command("run", "first", "--yes", fails=True)
    assert "This would be marked correct" in output


def test_our_own_set_is_ready_to_use(
    comparison: Comparison, ai: FakeProvider, capsys: pytest.CaptureFixture[str]
) -> None:
    """Runs it all with the stand-ins, but saves the result somewhere else."""
    for part in ("content", "conversations.yaml"):
        (comparison.folder / part).rename(comparison.folder / f"old-{part}")
        (comparison.folder / part).symlink_to(FOLDER / part)

    comparison.run()

    conversations = comparison.saved()["conversations"]
    assert len({each["name"] for each in conversations}) == len(conversations) >= 20
    assert sum(each["trick"] for each in conversations) >= 8
    assert len({each["expected_mistake"] for each in conversations}) >= 7
    assert not any(reply["failed"] for each in conversations for reply in each["replies"])
