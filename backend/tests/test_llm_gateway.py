"""Every provider must pass these same tests."""

import asyncio
import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.config import ModelSettings, settings
from app.core.logs import configure_logs
from app.llm.__main__ import main
from app.llm.gateway import LLMError, Message, Reply, open_gateway
from app.llm.providers import OpenAI, Question
from tests.ai_providers import KEY, Ending, FakeProvider, Provider, fake_provider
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
def tutor_model(provider: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Set up the tutor's model the way a deployment would."""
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


@pytest.fixture
def ask(tutor_model: None) -> Ask:
    def ask(**options: Any) -> Reply:
        async def run() -> Reply:
            async with open_gateway() as gateway:
                return await gateway.ask(
                    "tutor", CONVERSATION, instructions="Never give the answer.", **options
                )

        return asyncio.run(run())

    return ask


@dataclass
class Received:
    """What a caller got from a stream."""

    pieces: list[str] = field(default_factory=list)
    reply: Reply | None = None
    error: LLMError | None = None


Stream = Callable[..., Received]


@pytest.fixture
def stream(tutor_model: None) -> Stream:
    """Stream a reply from the tutor model, optionally leaving after some pieces."""

    def stream(*, leave_after: int | None = None, **options: Any) -> Received:
        received = Received()

        async def run() -> None:
            async with (
                open_gateway() as gateway,
                gateway.stream(
                    "tutor", CONVERSATION, instructions="Never give the answer.", **options
                ) as reply,
            ):
                async for piece in reply:
                    received.pieces.append(piece)
                    if len(received.pieces) == leave_after:
                        return
                received.reply = reply.finished

        try:
            asyncio.run(run())
        except LLMError as error:
            received.error = error
        return received

    return stream


def name_model(monkeypatch: pytest.MonkeyPatch, name: str) -> str:
    """Give the tutor's model its own name, so a test finds only its own records."""
    model = settings.llm_tutor.model_copy(update={"model": f"{settings.llm_tutor.provider}-{name}"})
    monkeypatch.setattr(settings, "llm_tutor", model)
    return model.model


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


# Streaming: the reply arrives in pieces, as the model writes it


def test_a_streamed_reply_arrives_in_pieces(stream: Stream, provider: FakeProvider) -> None:
    provider.will_stream("Which part ", "of the force ", "makes the angle θ?")

    received = stream()

    assert received.pieces == ["Which part ", "of the force ", "makes the angle θ?"]


def test_pieces_arrive_before_the_reply_is_finished(
    tutor_model: None, provider: FakeProvider
) -> None:
    provider.will_stream("First", pause=1.5)

    async def time_to_first_piece() -> float:
        async with open_gateway() as gateway:
            started = time.perf_counter()
            async with gateway.stream("tutor", CONVERSATION) as reply:
                async for _ in reply:
                    return time.perf_counter() - started
        raise AssertionError("nothing arrived")

    assert asyncio.run(time_to_first_piece()) < 1


def test_a_finished_stream_says_what_it_used(stream: Stream, provider: FakeProvider) -> None:
    provider.will_stream("Try ", "again")

    assert stream().reply == Reply(
        text="Try again",
        cut_short=False,
        input_tokens=12,
        output_tokens=30,
        cost_inr=Decimal("0.0312"),
    )


def test_streaming_sends_the_same_conversation_as_asking(
    ask: Ask, stream: Stream, provider: FakeProvider
) -> None:
    provider.will_reply("ok")
    provider.will_stream("ok")

    ask(max_output_tokens=200)
    stream(max_output_tokens=200)

    asked, streamed = provider.requests
    if provider.name == "gemini":
        assert streamed["path"] == "/models/gemini-small:streamGenerateContent?alt=sse"
        assert streamed["body"] == asked["body"]
    else:
        assert streamed["path"] == "/chat/completions"
        extra = {"stream": True, "stream_options": {"include_usage": True}}
        assert streamed["body"] == asked["body"] | extra


def test_a_stream_says_when_it_was_cut_short(stream: Stream, provider: FakeProvider) -> None:
    provider.will_stream("The torque is", ending="cut_short")

    reply = stream().reply

    assert reply is not None
    assert reply.cut_short is True


@pytest.mark.parametrize("status", [429, 503])
def test_a_stream_tries_again_if_nothing_has_arrived(
    stream: Stream, provider: FakeProvider, status: int
) -> None:
    provider.will_fail(status)
    provider.will_stream(ending="broken_off")
    provider.will_stream("Here now")

    assert stream().pieces == ["Here now"]
    assert len(provider.requests) == 3


@pytest.mark.parametrize("ending", ["broken_off", "error"])
def test_a_stream_never_starts_again_once_text_has_arrived(
    stream: Stream, provider: FakeProvider, ending: Ending
) -> None:
    """The student has already read the first piece. A second try would say something different."""
    provider.will_stream("Which part", ending=ending)

    received = stream()

    assert received.pieces == ["Which part"]
    assert received.error is not None
    assert received.error.reason == "unavailable"
    assert len(provider.requests) == 1


def test_a_stream_gives_up_when_the_provider_stalls(
    stream: Stream, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_timeout_seconds", 0.3)
    provider.will_stream("Which part", pause=2)

    received = stream()

    assert received.pieces == ["Which part"]
    assert received.error is not None
    assert received.error.reason == "unavailable"


def test_a_long_reply_is_fine_while_pieces_keep_coming(
    stream: Stream, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The time limit is for each wait, not for the whole reply."""
    monkeypatch.setattr(settings, "llm_timeout_seconds", 0.3)
    pieces = [f"word{number} " for number in range(60)]  # at least 0.6 seconds
    provider.will_stream(*pieces)

    assert stream().pieces == pieces


@pytest.mark.parametrize("pieces", [(), ("Which part",)])
def test_a_stream_says_when_the_provider_refuses(
    stream: Stream, provider: FakeProvider, pieces: tuple[str, ...]
) -> None:
    """A safety filter can step in before the reply or halfway through."""
    provider.will_stream(*pieces, ending="refused")

    received = stream()

    assert received.pieces == list(pieces)
    assert received.error is not None
    assert received.error.reason == "no_reply"
    assert len(provider.requests) == 1


def test_a_stream_with_a_wrong_key_is_not_repeated(stream: Stream, provider: FakeProvider) -> None:
    provider.will_fail(401)

    received = stream()

    assert received.error is not None
    assert received.error.reason == "rejected"
    assert len(provider.requests) == 1


def test_records_every_stream_with_its_cost(
    stream: Stream, provider: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = name_model(monkeypatch, "streamed")
    provider.will_fail(503)
    provider.will_stream("ok")
    provider.will_stream("Which part", ending="broken_off")

    stream()
    stream()

    worked, broke_off = recorded(database, model)
    assert (worked["outcome"], worked["tries"]) == ("ok", 2)
    assert (worked["input_tokens"], worked["output_tokens"]) == (12, 30)
    assert worked["cost_inr"] == Decimal("0.031200")
    assert (broke_off["outcome"], broke_off["tries"]) == ("unavailable", 1)


def test_unreported_usage_is_unknown_and_not_free(
    stream: Stream, provider: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Some services never say what a stream used. Saving 0 would hide the cost."""
    model = name_model(monkeypatch, "no-usage")
    provider.will_stream("ok", reports_usage=False)

    reply = stream().reply

    assert reply is not None
    assert (reply.input_tokens, reply.output_tokens, reply.cost_inr) == (None, None, None)
    [request] = recorded(database, model)
    assert request["outcome"] == "ok"
    assert (request["input_tokens"], request["output_tokens"]) == (None, None)
    assert request["cost_inr"] is None


def test_leaving_a_stream_stops_the_provider_and_is_recorded(
    stream: Stream, provider: FakeProvider, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The answer check stops a reply this way. Text nobody will read still costs money."""
    model = name_model(monkeypatch, "left")
    planned = provider.will_stream(*["word "] * 200)

    received = stream(leave_after=1)

    assert received.pieces == ["word "]
    assert planned.left_early.wait(timeout=3)
    [request] = recorded(database, model)
    assert request["outcome"] == "interrupted"


def test_logs_never_contain_a_streamed_conversation(
    stream: Stream, provider: FakeProvider, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logs()
    provider.will_stream("Nice work Asha")
    provider.will_stream("Nice work Asha", ending="error")

    stream()
    stream()

    output = capsys.readouterr()
    logs = output.out + output.err
    for private in (STUDENT_TEXT, "Nice work Asha", "Never give the answer", KEY):
        assert private not in logs
    entries = [json.loads(line) for line in output.out.splitlines()]
    assert [entry["outcome"] for entry in entries if entry["event"] == "llm request"] == [
        "ok",
        "unavailable",
    ]


def test_the_stand_in_model_can_stream_too(tutor_model: None, provider: FakeProvider) -> None:
    """Developers without a key still see a conversation work."""

    async def run() -> tuple[str, Reply | None]:
        async with open_gateway() as gateway, gateway.stream("check", CONVERSATION) as reply:
            return "".join([piece async for piece in reply]), reply.finished

    text, finished = asyncio.run(run())

    assert text
    assert finished is not None
    assert (finished.text, finished.cost_inr) == (text, Decimal(0))
    assert provider.requests == []
