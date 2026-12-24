"""The AI's choice of what helps next. Code says what is allowed, and refuses anything else."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.models.attempts import Attempt, AttemptStatus
from app.services.attempt_rules import HINT_KINDS, offers_fresh_problem, status_of
from app.services.tutor.events import Offer

Action = Literal["ask", "explain", "unlock_hint", "suggest_retry", "offer_fresh_problem"]

LONGEST_DESCRIPTION = 200
SHARED_WORDS = 4  # this many in a row are the student's own words
PHONE_NUMBER = re.compile(r"(?:\d[\s-]?){7,}")


class Choice(BaseModel):
    action: Action
    mistake: str | None = None  # the code of a Likely Mistake
    unlisted_mistake: str | None = None
    problem: str | None = None


SAFE_CHOICE = Choice(action="ask")


@dataclass(frozen=True)
class Options:
    """What the AI can pick from right now."""

    actions: list[Action]
    mistakes: dict[str, str]  # code to name
    fresh_problems: list[Offer]


def options_for(attempt: Attempt, mistakes: dict[str, str], unseen: list[Offer]) -> Options:
    actions: list[Action] = ["ask", "explain"]
    if status_of(attempt) == AttemptStatus.OPEN:
        if attempt.hints_unlocked < len(HINT_KINDS):
            actions.append("unlock_hint")
        actions.append("suggest_retry")
    if offers_fresh_problem(attempt) and unseen:
        actions.append("offer_fresh_problem")
    return Options(actions, mistakes, unseen)


def read_choice(text: str, options: Options) -> Choice | None:
    """None if it can't be read or isn't allowed."""
    try:  # models often put other text around the JSON
        choice = Choice.model_validate_json(text[text.find("{") : text.rfind("}") + 1])
    except ValidationError:
        return None
    if choice.action not in options.actions:
        return None
    if choice.mistake and (choice.unlisted_mistake or choice.mistake not in options.mistakes):
        return None
    offered = {problem.code for problem in options.fresh_problems}
    if choice.action == "offer_fresh_problem" and choice.problem not in offered:
        return None
    if choice.unlisted_mistake:  # nobody has approved it, so it can only be a question
        return choice.model_copy(update={"action": "ask"})
    return choice


def is_impersonal(description: str, own_words: Sequence[str], name: str) -> bool:
    """Whether the content team can keep this without learning who it was about."""
    if len(description) > LONGEST_DESCRIPTION or "@" in description:
        return False
    if PHONE_NUMBER.search(description):
        return False
    words = _words(description)
    if set(words) & set(_words(name)):
        return False
    runs = _runs(words)
    return not any(runs & _runs(_words(text)) for text in own_words)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _runs(words: list[str]) -> set[tuple[str, ...]]:
    return {
        tuple(words[start : start + SHARED_WORDS]) for start in range(len(words) - SHARED_WORDS + 1)
    }
