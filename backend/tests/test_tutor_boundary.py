"""LangGraph stays in one folder, so that it can be replaced and can't be used without our rules."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
LANGGRAPH = re.compile(r"^\s*(?:from|import)\s+(?:langgraph|langchain|langsmith)\w*", re.MULTILINE)


def test_only_the_tutor_uses_langgraph() -> None:
    using = {path for path in APP.rglob("*.py") if LANGGRAPH.search(path.read_text("utf-8"))}

    assert using
    assert {path for path in using if APP / "services" / "tutor" not in path.parents} == set()
