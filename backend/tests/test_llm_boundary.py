"""Only app/llm may talk to AI providers. Elsewhere, costs, limits and privacy rules don't apply."""

import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app"
DIRECT_USE = re.compile(
    r"^\s*(?:from|import)\s+(?:google\.genai|google\.generativeai|vertexai|openai|anthropic|ollama"
    r"|litellm|langchain_(?:google|openai|anthropic|ollama|community)\w*)\b"
    r"|generativelanguage\.googleapis|aiplatform\.googleapis|api\.openai\.com|api\.anthropic\.com",
    re.MULTILINE,
)


def test_nothing_outside_the_gateway_talks_to_a_provider() -> None:
    outside = [path for path in APP.rglob("*.py") if APP / "llm" not in path.parents]

    assert len(outside) > 10
    assert [str(path) for path in outside if DIRECT_USE.search(path.read_text("utf-8"))] == []


@pytest.mark.parametrize(
    "code",
    [
        "import openai",
        "from google.genai import Client",
        "    from langchain_openai import ChatOpenAI",
        'URL = "https://generativelanguage.googleapis.com/v1beta"',
    ],
)
def test_the_check_notices(code: str) -> None:
    assert DIRECT_USE.search(code)
