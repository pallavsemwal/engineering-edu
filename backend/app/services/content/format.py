"""The one content format the app knows. Every source is converted into these models.

It follows docs/content/physics/rotational-motion-content/content-format-guide.md, plus an
optional `unit` on Concepts. `review` is read but never saved: it can hold people's names, and
everything starts here as a draft.
"""

import re
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
)
from pydantic import StringConstraints as Text

KEYS = ("A", "B", "C", "D")
PROBLEM_TYPES = ("numeric", "mcq_single", "mcq_multi")


def _matches(pattern: str, message: str) -> AfterValidator:
    def check(value: str) -> str:
        if not re.fullmatch(pattern, value):
            raise ValueError(message)
        return value

    return AfterValidator(check)


def _known_keys(keys: list[str]) -> list[str]:
    if not keys or not set(keys) <= set(KEYS) or len(set(keys)) < len(keys):
        raise ValueError("Should be one or more of A, B, C and D, such as A or [A, C].")
    return sorted(keys)


PART = r"[A-Z][A-Z0-9_]*"
ConceptCode = Annotated[
    str,
    _matches(
        rf"{PART}\.{PART}\.{PART}",
        "Should be SUBJECT.CHAPTER.CONCEPT in capitals, such as PHY.ROT.TORQUE.",
    ),
]
ProblemCode = Annotated[
    str,
    _matches(
        rf"{PART}-{PART}-{PART}-[0-9]{{4}}",
        "Should be the concept code with dashes and 4 digits, such as PHY-ROT-TORQUE-0001.",
    ),
]
MistakeCode = Annotated[
    str, _matches(PART, "Should be capitals, digits and underscores, such as TORQUE_WRONG_ARM.")
]
Name = Annotated[str, Text(strip_whitespace=True, min_length=1, max_length=200)]
Prose = Annotated[str, Text(strip_whitespace=True, min_length=1, max_length=10_000)]
OptionalProse = Annotated[str, Text(strip_whitespace=True, max_length=10_000)]
Number = Annotated[float, Field(allow_inf_nan=False)]
Key = Literal["A", "B", "C", "D"]
KeySet = Annotated[
    list[str],
    BeforeValidator(lambda value: [value] if isinstance(value, str) else value),
    AfterValidator(_known_keys),
]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Review(Part):
    status: Literal["draft", "in_review", "approved", "rejected"]
    author: OptionalProse = ""
    reviewer: OptionalProse = ""
    notes: OptionalProse = ""


class Reviewed(Part):
    review: Review = Field(exclude=True)


class Mistake(Part):
    code: MistakeCode
    label: Prose


class ConceptContent(Reviewed):
    concept: ConceptCode
    name: Name
    subject: Name
    unit: Name | None = None
    chapter: Name
    prerequisites: list[ConceptCode]
    misconceptions: list[Mistake] = Field(min_length=2)


ImageName = Annotated[
    str,
    _matches(
        r"[a-z0-9-]{1,100}\.[a-z0-9]{1,5}",
        "Use only lowercase letters, digits and dashes in an image's name, such as lever-30.svg.",
    ),
]


class Image(Part):
    file: ImageName
    alt: Prose


class PlacedImage(Image):
    placement: Literal["stem", "option", "step", "hint", "explanation"]


class Step(Part):
    text: OptionalProse = ""
    latex: OptionalProse = ""
    image: Image | None = None


class HintWithImage(Part):
    text: Prose
    image: Image


# Plain text, or text and an image. Saved as it was written.
Hint = Annotated[
    Annotated[str, Text(strip_whitespace=True, min_length=1, max_length=10_000), Tag("text")]
    | Annotated[HintWithImage, Tag("image")],
    Discriminator(lambda value: "image" if isinstance(value, dict | HintWithImage) else "text"),
]


class Hints(Part):
    nudge: Hint
    principle: Hint
    guided_step: Hint
    walkthrough: Hint


class Explanation(Part):
    style: Literal["analogy", "diagram_first", "algebra_first"]
    text: Prose
    image: Image | None = None


class ProblemContent(Reviewed):
    id: ProblemCode
    version: int = Field(ge=1, le=10_000)
    concept: ConceptCode
    also_tests: list[ConceptCode] = []
    difficulty: int = Field(ge=1, le=5)
    source: Literal["original", "pyq", "adapted"]
    source_ref: OptionalProse = ""
    estimated_minutes: Number = Field(gt=0, le=600)
    stem: Prose
    images: list[PlacedImage] = []
    solution_steps: list[Step] = Field(min_length=1)
    hints: Hints
    alternate_explanations: list[Explanation] = Field(min_length=1)


class LikelyMistake(Part):
    code: MistakeCode
    feedback: Prose


class NumericAnswer(Part):
    value: Number
    unit: OptionalProse
    tolerance: Number = Field(ge=0)


class NumericMistake(LikelyMistake):
    wrong_answer: Number


class NumericProblem(ProblemContent):
    type: Literal["numeric"]
    answer: NumericAnswer
    misconceptions: list[NumericMistake] = Field(min_length=1)


class Option(Part):
    key: Key
    text: Prose
    image: Image | None = None


class ChoiceAnswer(Part):
    keys: list[Key] = Field(min_length=1)


class ChoiceMistake(LikelyMistake):
    wrong_answer: KeySet


class ChoiceProblem(ProblemContent):
    type: Literal["mcq_single", "mcq_multi"]
    options: list[Option]
    answer: ChoiceAnswer
    misconceptions: list[ChoiceMistake] = Field(min_length=1)


Problem = NumericProblem | ChoiceProblem


def to_saved(content: ConceptContent | Problem) -> dict[str, Any]:
    """What goes in the database. The version has its own column."""
    return content.model_dump(mode="json", exclude={"version"})
