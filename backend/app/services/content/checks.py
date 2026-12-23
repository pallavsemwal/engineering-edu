"""Check one Concept or Problem on its own, and explain what is wrong in plain English."""

import re
from collections.abc import Iterator
from typing import Any, Literal

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from app.services.content.format import (
    KEYS,
    PROBLEM_TYPES,
    ChoiceProblem,
    ConceptContent,
    NumericProblem,
    Problem,
)
from app.services.content.marking import is_within_tolerance
from app.services.content.sources import Document, Issue
from app.services.content.yaml_files import Path, show

MESSAGES = {
    "missing": "This field is missing.",
    "extra_forbidden": "This field isn't in the format. Check the spelling in the format guide.",
    "string_too_short": "This is empty.",
    "string_too_long": "This is too long. The limit is {max_length} characters.",
    "string_type": "This should be text.",
    "too_short": "This needs at least {min_length}.",
    "list_type": "This should be a list, with each item on its own line after a dash.",
    "model_type": "This should have fields of its own, indented below it.",
    "literal_error": "This should be one of: {expected}.",
    "float_parsing": "This should be a plain number, such as 2.5.",
    "float_type": "This should be a plain number, such as 2.5.",
    "finite_number": "This should be a plain number, such as 2.5.",
    "int_parsing": "This should be a whole number, such as 3.",
    "int_type": "This should be a whole number, such as 3.",
    "greater_than": "This should be more than {gt}.",
    "greater_than_equal": "This should be {ge} or more.",
    "less_than_equal": "This should be {le} or less.",
}

Found = tuple[Path, str]


def issue(
    document: Document, path: Path, message: str, level: Literal["error", "warning"] = "error"
) -> Issue:
    """Point at the field, or at the closest thing around it that has a line."""
    nearest = path
    while nearest and nearest not in document.lines:
        nearest = nearest[:-1]
    return Issue(level, message, document.file, show(path) or None, document.lines.get(nearest))


def check_concept(document: Document) -> tuple[ConceptContent | None, list[Issue]]:
    try:
        concept = ConceptContent.model_validate(document.data)
    except ValidationError as error:
        return None, _explain(document, error)
    found = list(_concept_errors(concept)) + list(_maths_errors(concept.model_dump()))
    return concept, [issue(document, path, message) for path, message in found]


def check_problem(document: Document) -> tuple[Problem | None, list[Issue]]:
    kind = document.data.get("type") if isinstance(document.data, dict) else None
    if kind not in PROBLEM_TYPES:
        # The other fields depend on the type, so there is no point in checking them yet.
        message = f"This should be one of: {', '.join(PROBLEM_TYPES)}."
        return None, [issue(document, ("type",), message)]
    try:
        problem: Problem = (
            NumericProblem.model_validate(document.data)
            if kind == "numeric"
            else ChoiceProblem.model_validate(document.data)
        )
    except ValidationError as error:
        return None, _explain(document, error)
    errors = [*_problem_errors(problem), *_maths_errors(problem.model_dump())]
    return problem, [
        *(issue(document, path, message) for path, message in errors),
        *(issue(document, path, message, "warning") for path, message in _warnings(problem)),
    ]


def _explain(document: Document, error: ValidationError) -> list[Issue]:
    return [
        issue(document, _place(details["loc"]), _message(details))
        for details in error.errors(include_url=False)
    ]


def _place(path: Path) -> Path:
    """A Hint can be written in two ways, and pydantic adds which one it tried."""
    return (*path[:2], *path[3:]) if path[0] == "hints" else path


def _message(details: ErrorDetails) -> str:
    if details["loc"][-1] == "alt" and details["type"] in ("missing", "string_too_short"):
        return "Describe the image here. Screen readers and the AI tutor rely on it."
    context: dict[str, Any] = details.get("ctx", {})
    if details["type"] == "value_error":
        return str(context["error"])
    return MESSAGES.get(details["type"], details["msg"]).format(**context)


def _concept_errors(concept: ConceptContent) -> Iterator[Found]:
    codes = [mistake.code for mistake in concept.misconceptions]
    for number, code in enumerate(codes):
        if code in codes[:number]:
            yield ("misconceptions", number, "code"), f"{code} is listed twice."
    for number, code in enumerate(concept.prerequisites):
        if code == concept.concept:
            yield ("prerequisites", number), "A Concept can't need itself first."


def _problem_errors(problem: Problem) -> Iterator[Found]:
    if problem.id.rpartition("-")[0] != problem.concept.replace(".", "-"):
        yield ("concept",), "This doesn't match the id, which must start with the concept code."
    if problem.concept in problem.also_tests:
        place = problem.also_tests.index(problem.concept)
        yield ("also_tests", place), "This is already the main concept. List only other concepts."
    if problem.source != "original" and not problem.source_ref:
        yield ("source_ref",), "Give the paper, year and question number this comes from."
    for number, image in enumerate(problem.images):
        if image.placement != "stem":
            message = (
                f"Put this image inside the {image.placement} it belongs to, not in this list."
            )
            yield ("images", number, "placement"), message
    for number, step in enumerate(problem.solution_steps):
        if not step.text and not step.latex:
            yield ("solution_steps", number), "This step needs text, latex or both."
    if isinstance(problem, ChoiceProblem):
        yield from _choice_errors(problem)
    else:
        yield from _numeric_errors(problem)


def _numeric_errors(problem: NumericProblem) -> Iterator[Found]:
    for number, mistake in enumerate(problem.misconceptions):
        if _is_the_answer(problem, mistake.wrong_answer):
            yield ("misconceptions", number, "wrong_answer"), "This would be marked correct."


def _choice_errors(problem: ChoiceProblem) -> Iterator[Found]:
    if tuple(option.key for option in problem.options) != KEYS:
        yield ("options",), "List the options A, B, C and D, in that order and once each."
    keys = set(problem.answer.keys)
    if len(keys) < len(problem.answer.keys):
        yield ("answer", "keys"), "An option is listed twice."
    elif problem.type == "mcq_single" and len(keys) > 1:
        yield ("answer", "keys"), "mcq_single has one right option. Use mcq_multi for several."
    for number, mistake in enumerate(problem.misconceptions):
        if set(mistake.wrong_answer) == keys:
            yield ("misconceptions", number, "wrong_answer"), "This would be marked correct."


def _warnings(problem: Problem) -> Iterator[Found]:
    if isinstance(problem, NumericProblem):
        last = problem.solution_steps[-1]
        numbers = re.findall(r"-?\d+(?:\.\d+)?", f"{last.text} {last.latex}")
        if not any(_is_the_answer(problem, float(number)) for number in numbers):
            path = ("solution_steps", len(problem.solution_steps) - 1)
            yield path, "The answer doesn't appear in the last step. Check that they agree."


def _is_the_answer(problem: NumericProblem, value: float) -> bool:
    return is_within_tolerance(value, problem.answer.value, problem.answer.tolerance)


def _maths_errors(value: Any, path: Path = ()) -> Iterator[Found]:
    """Maths that certainly won't display. The approver screen shows the rest."""
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from _maths_errors(inner, (*path, name))
    elif isinstance(value, list):
        for number, inner in enumerate(value):
            yield from _maths_errors(inner, (*path, number))
    elif isinstance(value, str):
        plain = re.sub(r"\\.", "", value, flags=re.DOTALL)  # ignore \$, \{ and other commands
        if path[-1] == "latex":
            if "$" in plain:
                yield path, "Leave out the $ signs here. This field is all maths."
            maths = [plain]
        else:
            pieces = plain.split("$")
            if len(pieces) % 2 == 0:
                yield path, "A $ is missing. Maths needs one before it and one after it."
                return
            maths = pieces[1::2]
        if not all(_brackets_match(piece) for piece in maths):
            yield path, "The { and } in this maths don't match."


def _brackets_match(maths: str) -> bool:
    depth = 0
    for char in maths:
        depth += (char == "{") - (char == "}")
        if depth < 0:
            return False
    return depth == 0
