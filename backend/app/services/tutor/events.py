"""What the student's app hears about while a reply is made."""

from dataclasses import dataclass

from app.services.attempts import Hint
from app.services.tutor.allowance import Allowance


@dataclass(frozen=True)
class Offer:
    """A Fresh Problem. Also how it is saved with the turn."""

    code: str
    concept: str
    type: str
    difficulty: int
    estimated_minutes: float


@dataclass(frozen=True)
class Said:
    text: str


@dataclass(frozen=True)
class HintShown:
    hint: Hint


@dataclass(frozen=True)
class FreshProblemOffered:
    problem: Offer


@dataclass(frozen=True)
class Finished:
    assisted: bool
    replies: Allowance


@dataclass(frozen=True)
class Failed:
    message: str


Shown = HintShown | FreshProblemOffered
Event = Said | Shown | Finished | Failed
