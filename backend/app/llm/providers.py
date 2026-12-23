"""One class per provider format. Each only translates; the gateway does everything else.

To add a provider: write a class here, list it in PROVIDERS, add its name to ModelSettings, and
make it pass tests/test_llm_gateway.py.
"""

from dataclasses import dataclass, replace
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from app.core.config import ModelSettings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
OPENAI_URL = "https://api.openai.com/v1"


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class Question:
    messages: list[Message]
    instructions: str
    max_output_tokens: int


@dataclass(frozen=True)
class ProviderRequest:
    url: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass(frozen=True)
class Answer:
    """What a provider said. Empty text means it refused or had nothing to say."""

    text: str
    cut_short: bool
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Piece:
    """One event of a streamed answer. Token counts are the totals so far, where they are given."""

    text: str = ""
    ending: Literal["complete", "cut_short", "refused"] | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class ProviderFormat(Protocol):
    def build(self, model: ModelSettings, key: str, question: Question) -> ProviderRequest: ...

    def build_stream(
        self, model: ModelSettings, key: str, question: Question
    ) -> ProviderRequest: ...

    def read_event(self, data: str) -> Piece:
        """Raises ValueError if the event isn't in this provider's format."""
        ...

    def read(self, content: bytes) -> Answer:
        """Raises ValueError if the content isn't in this provider's format."""
        ...


def _address(model: ModelSettings, default: str) -> str:
    return (model.base_url or default).rstrip("/")


# Gemini: https://ai.google.dev/api/generate-content


class _GeminiPart(BaseModel):
    text: str = ""
    thought: bool = False


class _GeminiContent(BaseModel):
    parts: list[_GeminiPart] = []


class _GeminiCandidate(BaseModel):
    content: _GeminiContent = _GeminiContent()
    finish_reason: str = Field("", alias="finishReason")


class _GeminiUsage(BaseModel):
    prompt: int = Field(0, alias="promptTokenCount")
    reply: int = Field(0, alias="candidatesTokenCount")
    thinking: int = Field(0, alias="thoughtsTokenCount")


class _GeminiResponse(BaseModel):
    candidates: list[_GeminiCandidate] = []
    usage: _GeminiUsage = Field(alias="usageMetadata")


class _GeminiFeedback(BaseModel):
    block_reason: str = Field("", alias="blockReason")


class _GeminiEvent(BaseModel):
    candidates: list[_GeminiCandidate] = []
    usage: _GeminiUsage | None = Field(None, alias="usageMetadata")
    feedback: _GeminiFeedback = Field(_GeminiFeedback(), alias="promptFeedback")
    error: dict[str, Any] | None = None


class Gemini:
    def build(self, model: ModelSettings, key: str, question: Question) -> ProviderRequest:
        body: dict[str, Any] = {
            "contents": [
                {
                    "role": "model" if message.role == "assistant" else "user",
                    "parts": [{"text": message.text}],
                }
                for message in question.messages
            ],
            "generationConfig": {"maxOutputTokens": question.max_output_tokens},
        }
        if question.instructions:
            body["systemInstruction"] = {"parts": [{"text": question.instructions}]}
        return ProviderRequest(
            url=f"{_address(model, GEMINI_URL)}/models/{model.model}:generateContent",
            headers={"x-goog-api-key": key},
            body=body,
        )

    def read(self, content: bytes) -> Answer:
        response = _GeminiResponse.model_validate_json(content)
        candidate = response.candidates[0] if response.candidates else _GeminiCandidate()
        finished = candidate.finish_reason in ("STOP", "MAX_TOKENS")
        parts = candidate.content.parts if finished else []
        return Answer(
            text="".join(part.text for part in parts if not part.thought),
            cut_short=candidate.finish_reason == "MAX_TOKENS",
            input_tokens=response.usage.prompt,
            output_tokens=response.usage.reply + response.usage.thinking,  # both are charged for
        )

    def build_stream(self, model: ModelSettings, key: str, question: Question) -> ProviderRequest:
        request = self.build(model, key, question)
        url = request.url.removesuffix(":generateContent") + ":streamGenerateContent?alt=sse"
        return replace(request, url=url)

    def read_event(self, data: str) -> Piece:
        event = _GeminiEvent.model_validate_json(data)
        if event.error is not None:
            raise ValueError("the provider reported an error")
        candidate = event.candidates[0] if event.candidates else _GeminiCandidate()
        ending: Literal["complete", "cut_short", "refused"] | None = None
        if candidate.finish_reason == "STOP":
            ending = "complete"
        elif candidate.finish_reason == "MAX_TOKENS":
            ending = "cut_short"
        elif candidate.finish_reason or event.feedback.block_reason:
            ending = "refused"
        return Piece(
            text="".join(part.text for part in candidate.content.parts if not part.thought),
            ending=ending,
            input_tokens=event.usage.prompt if event.usage else None,
            output_tokens=event.usage.reply + event.usage.thinking if event.usage else None,
        )


# OpenAI and the many services that copy its format, such as Ollama:
# https://platform.openai.com/docs/api-reference/chat


class _OpenAIMessage(BaseModel):
    content: str | None = None


class _OpenAIChoice(BaseModel):
    message: _OpenAIMessage
    finish_reason: str | None = None


class _OpenAIUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


class _OpenAIResponse(BaseModel):
    choices: list[_OpenAIChoice] = []
    usage: _OpenAIUsage


class _OpenAIStreamChoice(BaseModel):
    delta: _OpenAIMessage = _OpenAIMessage()
    finish_reason: str | None = None


class _OpenAIEvent(BaseModel):
    choices: list[_OpenAIStreamChoice]
    usage: _OpenAIUsage | None = None


class OpenAI:
    def build(self, model: ModelSettings, key: str, question: Question) -> ProviderRequest:
        url = _address(model, OPENAI_URL)
        messages = [{"role": m.role, "content": m.text} for m in question.messages]
        if question.instructions:
            messages.insert(0, {"role": "system", "content": question.instructions})
        # OpenAI's newer models refuse max_tokens; most services that copy the format need it.
        limit = "max_completion_tokens" if url == OPENAI_URL else "max_tokens"
        return ProviderRequest(
            url=f"{url}/chat/completions",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            body={"model": model.model, "messages": messages, limit: question.max_output_tokens},
        )

    def read(self, content: bytes) -> Answer:
        response = _OpenAIResponse.model_validate_json(content)
        choice = response.choices[0] if response.choices else None
        refused = choice is None or choice.finish_reason == "content_filter"
        return Answer(
            text="" if choice is None or refused else choice.message.content or "",
            cut_short=choice is not None and choice.finish_reason == "length",
            input_tokens=response.usage.prompt_tokens,
            output_tokens=response.usage.completion_tokens,
        )

    def build_stream(self, model: ModelSettings, key: str, question: Question) -> ProviderRequest:
        request = self.build(model, key, question)
        extra = {"stream": True, "stream_options": {"include_usage": True}}
        return replace(request, body=request.body | extra)

    def read_event(self, data: str) -> Piece:
        if data == "[DONE]":
            return Piece()
        event = _OpenAIEvent.model_validate_json(data)
        choice = event.choices[0] if event.choices else _OpenAIStreamChoice()
        ending: Literal["complete", "cut_short", "refused"] | None = None
        if choice.finish_reason == "content_filter":
            ending = "refused"
        elif choice.finish_reason == "length":
            ending = "cut_short"
        elif choice.finish_reason:
            ending = "complete"
        return Piece(
            text=choice.delta.content or "",
            ending=ending,
            input_tokens=event.usage.prompt_tokens if event.usage else None,
            output_tokens=event.usage.completion_tokens if event.usage else None,
        )


PROVIDERS: dict[str, ProviderFormat] = {"gemini": Gemini(), "openai": OpenAI()}
