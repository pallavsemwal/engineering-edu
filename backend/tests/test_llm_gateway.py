"""Every provider must pass these same tests."""

import asyncio
import json
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.config import ModelSettings, settings
from app.core.logs import configure_logs
from app.llm.__main__ import main
from app.llm.gateway import LLMError, Message, Reply, open_gateway
from app.llm.providers import OpenAI, Question
from tests.ai_providers import KEY, FakeProvider, Provider, fake_provider
from tests.databases import connect

STUDENT_TEXT = "I am Asha and I used the full 10 N"
CONVERSATION = [
    Message("user", "What is torque?"),
    Message("assistant", "What do you think?"),
    Message("user", STUDENT_TEXT),
]
PROVIDERS: list[Provider] = ["gemini", "openai"]


@pytest.fixture(params=PROVIDERS)
def provider(request: pytest.FixtureRequest) -> Iterator[FakeProvider]:
    with fake_provider(request.param) as provider:
        yield provider


Ask = Callable[..., Reply]


@pytest.fixture
def ask(provider: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch) -> Ask:
    """Ask the tutor model, set up the way a deployment would set it up."""
    monkeypatch.setattr(settings, "database_url", database)
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(KEY))
    monkeypatch.setattr(settings, "openai_api_key", SecretStr(KEY))
    monkeypatch.setattr(settings, "llm_retry_seconds", 0.01)
    model = ModelSettings(
        provider=provider.name,
        model=f"{provider.name}-small",
        base_url=provider.base_url,
        input_price=Decimal(100),
        output_price=Decimal(1000),
    )
    monkeypatch.setattr(settings, "llm_tutor", model)

    def ask(**options: Any) -> Reply:
        async def run() -> Reply:
            async with open_gateway() as gateway:
                return await gateway.ask(
                    "tutor", CONVERSATION, instructions="Never give the answer.", **options
                )

        return asyncio.run(run())

    return ask


def recorded(database: str, model: str) -> list[dict[str, Any]]:
    with connect(database) as connection:
        cursor = connection.execute(
            "SELECT job, provider, model, outcome, tries, input_tokens, output_tokens, cost_inr,"
            " duration_ms FROM llm_requests WHERE model = %s ORDER BY created_at",
            (model,),
        )
        names = [column.name for column in cursor.description or []]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def test_returns_the_reply_with_what_it_used(ask: Ask, provider: FakeProvider) -> None:
    provider.will_reply("Which part of the force turns it?")

    reply = ask()

    assert reply.text == "Which part of the force turns it?"
    assert reply.cut_short is False
    assert (reply.input_tokens, reply.output_tokens) == (12, 30)
    assert reply.cost_inr == Decimal("0.0312")  # (12 x 100 + 30 x 1000) / 1,000,000


def test_sends_the_conversation_in_the_providers_format(ask: Ask, provider: FakeProvider) -> None:
    provider.will_reply("ok")

    ask(max_output_tokens=200)

    [request] = provider.requests
    headers = {name.lower(): value for name, value in request["headers"].items()}
    if provider.name == "gemini":
        assert request["path"] == "/models/gemini-small:generateContent"
        assert headers["x-goog-api-key"] == KEY
        assert request["body"] == {
            "systemInstruction": {"parts": [{"text": "Never give the answer."}]},
            "contents": [
                {"role": "user", "parts": [{"text": "What is torque?"}]},
                {"role": "model", "parts": [{"text": "What do you think?"}]},
                {"role": "user", "parts": [{"text": STUDENT_TEXT}]},
            ],
            "generationConfig": {"maxOutputTokens": 200},
        }
    else:
        assert request["path"] == "/chat/completions"
        assert headers["authorization"] == f"Bearer {KEY}"
        assert request["body"] == {
            "model": "openai-small",
            "messages": [
                {"role": "system", "content": "Never give the answer."},
                {"role": "user", "content": "What is torque?"},
                {"role": "assistant", "content": "What do you think?"},
                {"role": "user", "content": STUDENT_TEXT},
            ],
            "max_tokens": 200,
        }


def test_says_when_a_reply_was_cut_short(ask: Ask, provider: FakeProvider) -> None:
    provider.will_reply("The torque is", cut_short=True)

    assert ask().cut_short is True


@pytest.mark.parametrize("status", [429, 500, 503])
def test_tries_again_after_a_temporary_failure(
    ask: Ask, provider: FakeProvider, status: int
) -> None:
    provider.will_fail(status)
    provider.will_reply("Here now")

    assert ask().text == "Here now"
    assert len(provider.requests) == 2


def test_gives_up_after_three_tries(ask: Ask, provider: FakeProvider) -> None:
    provider.will_fail(503)

    with pytest.raises(LLMError) as error:
        ask()

    assert error.value.reason == "unavailable"
    assert len(provider.requests) == 3


def test_gives_up_on_a_provider_that_hangs(
    ask: Ask, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_timeout_seconds", 0.2)
    provider.will_hang(2)

    with pytest.raises(LLMError) as error:
        ask()

    assert error.value.reason == "unavailable"


@pytest.mark.parametrize("status", [400, 401, 404])
def test_does_not_repeat_a_request_that_can_never_work(
    ask: Ask, provider: FakeProvider, status: int
) -> None:
    """A wrong key or model name: trying again only wastes time."""
    provider.will_fail(status)

    with pytest.raises(LLMError) as error:
        ask()

    assert error.value.reason == "rejected"
    assert len(provider.requests) == 1


def test_says_when_the_provider_refuses_to_answer(ask: Ask, provider: FakeProvider) -> None:
    provider.will_refuse()

    with pytest.raises(LLMError) as error:
        ask()

    assert error.value.reason == "no_reply"


def test_records_every_request_with_its_cost(
    ask: Ask, provider: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = settings.llm_tutor.model_copy(update={"model": f"{provider.name}-recorded"})
    monkeypatch.setattr(settings, "llm_tutor", model)
    provider.will_fail(503)
    provider.will_reply("ok")
    provider.will_fail(401)

    ask()
    with pytest.raises(LLMError):
        ask()

    worked, failed = recorded(database, model.model)
    assert worked.pop("duration_ms") >= 0
    assert worked == {
        "job": "tutor",
        "provider": provider.name,
        "model": model.model,
        "outcome": "ok",
        "tries": 2,
        "input_tokens": 12,
        "output_tokens": 30,
        "cost_inr": Decimal("0.031200"),
    }
    assert (failed["outcome"], failed["tries"], failed["cost_inr"]) == ("rejected", 1, None)


def test_logs_never_contain_the_conversation_or_the_key(
    ask: Ask, provider: FakeProvider, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logs()
    provider.will_reply("Nice work Asha")
    provider.will_fail(400)

    ask()
    with pytest.raises(LLMError):
        ask()

    output = capsys.readouterr()
    logs = output.out + output.err
    for private in (STUDENT_TEXT, "Nice work Asha", "Never give the answer", KEY):
        assert private not in logs
    entries = [json.loads(line) for line in output.out.splitlines()]
    assert [entry["outcome"] for entry in entries if entry["event"] == "llm request"] == [
        "ok",
        "rejected",
    ]


def test_a_reply_is_not_lost_when_it_cannot_be_recorded(
    ask: Ask, provider: FakeProvider, closed_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        settings, "database_url", f"postgresql+psycopg://u:p@127.0.0.1:{closed_port}/x"
    )
    provider.will_reply("Still here")

    assert ask().text == "Still here"


def test_each_job_can_use_a_different_model(
    ask: Ask, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the tutor uses the provider here. The others stay on the built-in stand-in."""

    async def run() -> Reply:
        async with open_gateway() as gateway:
            return await gateway.ask("check", CONVERSATION)

    reply = asyncio.run(run())

    assert reply.text
    assert reply.cost_inr == 0
    assert provider.requests == []


def test_openai_itself_gets_the_limit_under_its_newer_name() -> None:
    """OpenAI's newer models refuse max_tokens."""
    model = ModelSettings(provider="openai", model="some-model")

    body = OpenAI().build(model, KEY, Question([Message("user", "Hi")], "", 200)).body

    assert body["max_completion_tokens"] == 200
    assert "max_tokens" not in body


def test_a_reply_in_an_unknown_format_is_a_clear_error(ask: Ask, provider: FakeProvider) -> None:
    provider.plan.append((200, {"surprise": True}, 0))

    with pytest.raises(LLMError) as error:
        ask()

    assert error.value.reason == "unavailable"


def test_a_request_the_caller_gave_up_on_is_still_recorded(
    ask: Ask, provider: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = settings.llm_tutor.model_copy(update={"model": f"{provider.name}-interrupted"})
    monkeypatch.setattr(settings, "llm_tutor", model)
    provider.will_hang(1)

    async def give_up() -> None:
        async with open_gateway() as gateway:
            await asyncio.wait_for(gateway.ask("tutor", CONVERSATION), timeout=0.3)

    with pytest.raises(TimeoutError):
        asyncio.run(give_up())

    [request] = recorded(database, model.model)
    assert (request["outcome"], request["cost_inr"]) == ("interrupted", None)


def test_trying_a_model_from_the_command_line(
    ask: Ask, provider: FakeProvider, capsys: pytest.CaptureFixture[str]
) -> None:
    provider.will_reply("Torque turns things.")
    provider.will_fail(401)

    assert main(["tutor", "What is torque?"]) == 0
    assert "Torque turns things." in capsys.readouterr().out
    assert main(["tutor", "What is torque?"]) == 1
    assert "No reply (rejected)" in capsys.readouterr().out
