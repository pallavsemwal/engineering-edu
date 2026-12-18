"""Authors aren't programmers, so every error says what to fix and where."""

import pytest

from tests.content.pack import (
    CONCEPT,
    CONCEPT_FILE,
    FOLDER,
    MULTI,
    MULTI_FILE,
    NUMERIC,
    NUMERIC_FILE,
    PACK,
    SINGLE,
    SINGLE_FILE,
    count,
    import_content,
    query,
    refusal,
    zipped,
)
from tests.people import Person

MISTAKE = "misconceptions[1]"
# Each: what to change, what to change it to, the field, the text on the reported line,
# and words in the message.
BROKEN: dict[str, tuple[str, str, str | None, str, str]] = {
    "text for a number": ("value: 2.5", "value: 2.5 N m", "answer.value", "value:", "number"),
    "endless number": ("value: 2.5", "value: .inf", "answer.value", "value:", "number"),
    "too hard": ("difficulty: 2", "difficulty: 9", "difficulty", "difficulty:", "5 or less"),
    "unknown field": ("also_tests:", "also_test:", "also_test", "also_test:", "spelling"),
    "unknown type": ("type: numeric", "type: essay", "type", "type:", "mcq_single"),
    "no source": ("source: original", "source: pyq", "source_ref", "source_ref:", "paper"),
    "unknown mistake": (
        *("- code: FULL_FORCE", "- code: OTHER", f"{MISTAKE}.code"),
        *("code:", "_concept.yaml"),
    ),
    "right answer as a mistake": (
        *("wrong_answer: 5", "wrong_answer: 2.5", f"{MISTAKE}.wrong_answer"),
        *("wrong_answer:", "correct"),
    ),
    "words as a wrong number": (
        *("wrong_answer: 5", "wrong_answer: five", f"{MISTAKE}.wrong_answer"),
        *("wrong_answer:", "number"),
    ),
    "maths left open": ("Work out $10", "Work out 10", "hints.guided_step", "guided_step:", "$"),
    "$ in latex": (
        *("latex: |\n      F_", "latex: |\n      $F_", "solution_steps[1].latex"),
        *("latex:", "$"),
    ),
    "bracket left open": (
        *(r"2.5\,\text{N m}", r"2.5\,\text{N m", "solution_steps[2].latex"),
        *("latex:", "{"),
    ),
    "other file name": ("LEVER-0001", "LEVER-0009", "id", "id:", "file name"),
    "impossible code": (
        *("concept: PHY.TST.TORQUE_LEVER", "concept: torque", "concept"),
        *("concept:", "PHY.ROT.TORQUE"),
    ),
    "another concept": (
        *("concept: PHY.TST.TORQUE_LEVER", "concept: PHY.TST.OTHER", "concept"),
        *("concept:", "id"),
    ),
    "not a list": ("also_tests: []", "also_tests: PHY.X.Y", "also_tests", "also_tests:", "list"),
    "main concept again": (
        *("also_tests: []", "also_tests: [PHY.TST.TORQUE_LEVER]", "also_tests[1]"),
        *("also_tests:", "main"),
    ),
    "written twice": (
        *("difficulty: 2", "difficulty: 2\ndifficulty: 3", "difficulty"),
        *("difficulty: 3", "twice"),
    ),
    "tab": ("difficulty: 2", "\tdifficulty: 2", None, "\tdifficulty", "tab"),
    "colon": ('source_ref: ""', "source_ref: Paper: 1", None, "Paper: 1", "|"),
    "yaml shortcut": ("also_tests: []", "also_tests: &a [*a]", None, "also_tests", "&"),
}


@pytest.mark.parametrize(("old", "new", "field", "line", "words"), BROKEN.values(), ids=BROKEN)
def test_errors_name_the_file_field_and_line(
    author: Person, old: str, new: str, field: str | None, line: str, words: str
) -> None:
    assert old in NUMERIC
    text = NUMERIC.replace(old, new, 1)

    error = refusal(author, {NUMERIC_FILE: text})

    assert (error["file"], error["field"]) == (NUMERIC_FILE, field)
    assert line in text.splitlines()[error["line"] - 1]
    assert words in error["message"]


@pytest.mark.parametrize(
    ("old", "new", "field", "words"),
    [
        ("keys: [D]", "keys: [A, D]", "answer.keys", "one"),
        ("keys: [D]", "keys: [E]", "answer.keys[1]", "'A', 'B', 'C' or 'D'"),
        ("  - key: C\n    text: 1.50\n", "", "options", "A, B, C and D"),
        ("wrong_answer: A", "wrong_answer: D", f"{MISTAKE}.wrong_answer", "correct"),
        ("wrong_answer: A", "wrong_answer: 3", f"{MISTAKE}.wrong_answer", "A, B, C"),
    ],
)
def test_errors_in_multiple_choice(
    author: Person, old: str, new: str, field: str, words: str
) -> None:
    assert old in SINGLE
    error = refusal(author, {SINGLE_FILE: SINGLE.replace(old, new)})
    assert (error["file"], error["field"]) == (SINGLE_FILE, field)
    assert words in error["message"]


def test_multiple_correct_compares_the_exact_set(author: Person) -> None:
    twice = refusal(author, {MULTI_FILE: MULTI.replace("[B, D]", "[B, B]")})
    assert (twice["field"], "twice" in twice["message"]) == ("answer.keys", True)
    same = refusal(author, {MULTI_FILE: MULTI.replace("[A, D]", "[D, B]")})
    assert "correct" in same["message"]


@pytest.mark.parametrize("hint", ["nudge", "principle", "guided_step", "walkthrough"])
def test_every_hint_is_needed(author: Person, hint: str) -> None:
    lines = NUMERIC.splitlines()
    start = next(number for number, line in enumerate(lines) if line.startswith(f"  {hint}:"))
    del lines[start : start + 2]

    error = refusal(author, {NUMERIC_FILE: "\n".join(lines)})

    assert error["field"] == f"hints.{hint}"
    assert lines[error["line"] - 1] == "hints:"
    assert "missing" in error["message"]


def test_blank_text_is_refused(author: Person) -> None:
    text = NUMERIC.replace("    Work out $10\\sin 30^\\circ$ first.", "    ")
    error = refusal(author, {NUMERIC_FILE: text})
    assert error["field"] == "hints.guided_step"
    assert "empty" in error["message"]


def test_a_solution_step_needs_text_or_maths(author: Person) -> None:
    before, after = NUMERIC.split("  - latex: |\n")
    text = before + "  - text: ''\nhints:" + after.split("hints:")[1]
    assert refusal(author, {NUMERIC_FILE: text})["field"] == "solution_steps[2]"


def test_concept_files_are_checked_too(author: Person) -> None:
    one = CONCEPT.replace("  - code: SIN_COS_SWAP\n    label: Uses cos where sin is needed\n", "")
    assert "at least 2" in refusal(author, {CONCEPT_FILE: one})["message"]
    same = CONCEPT.replace("SIN_COS_SWAP", "FULL_FORCE")
    assert "twice" in refusal(author, {CONCEPT_FILE: same})["message"]
    itself = CONCEPT.replace("[]", "[PHY.TST.TORQUE_LEVER]")
    assert "itself" in refusal(author, {CONCEPT_FILE: itself})["message"]


def test_a_unit_must_come_from_the_file_or_the_upload(author: Person, database: str) -> None:
    plain = PACK | {CONCEPT_FILE: CONCEPT.replace("unit: Mechanics\n", "")}
    assert refusal(author, plain)["field"] == "unit"

    assert import_content(author, plain, unit="Rotation")["status"] == "imported"
    assert query(database, "SELECT name FROM units") == [("Rotation",)]
    # Once the Chapter is in a Unit, nobody has to repeat it.
    assert import_content(author, plain)["status"] == "imported"


def test_a_problem_needs_its_concept_file_now_or_earlier(author: Person) -> None:
    alone = {NUMERIC_FILE: NUMERIC}
    report = import_content(author, alone)
    assert (report["status"], report["issues"][0]["field"]) == ("refused", "concept")

    assert import_content(author, {CONCEPT_FILE: CONCEPT})["status"] == "imported"
    assert import_content(author, alone)["problems"]["created"] == 1


def test_nothing_is_saved_if_any_file_has_an_error(author: Person, database: str) -> None:
    refusal(author, {NUMERIC_FILE: "id: ["})
    for table in ("subjects", "chapters", "concepts", "problems", "content_sets"):
        assert count(database, table) == 0


def test_reports_the_errors_in_every_file_at_once(author: Person) -> None:
    files = PACK | {
        CONCEPT_FILE: CONCEPT.replace("name: Lever arm\n", ""),
        NUMERIC_FILE: NUMERIC.replace("difficulty: 2", "difficulty: 9"),
        SINGLE_FILE: SINGLE.replace("version: 1", "version: one"),
    }
    issues = import_content(author, files)["issues"]
    # The broken Concept file doesn't also blame every Problem that uses it.
    assert [(issue["file"], issue["field"]) for issue in issues] == [
        (NUMERIC_FILE, "difficulty"),
        (SINGLE_FILE, "version"),
        (CONCEPT_FILE, "name"),
    ]


def test_the_same_code_in_two_files_is_refused(author: Person) -> None:
    copy = f"{FOLDER}copy/PHY-TST-TORQUE_LEVER-0001.yaml"
    assert "also in" in refusal(author, {copy: NUMERIC})["message"]


def test_a_very_long_list_of_errors_is_cut_short(
    author: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.services.content.imports.MAX_ISSUES", 2)
    report = import_content(author, dict.fromkeys(PACK, "x: 1"))
    assert len(report["issues"]) == 2
    assert report["errors"] > 2


def test_things_to_check_give_warnings(author: Person) -> None:
    image = "images:\n  - {file: a.svg, alt: A lever, placement: stem}\nanswer:\n"
    text = (
        NUMERIC.replace("also_tests: []", "also_tests: [MATH.VEC.COMPONENTS]")
        .replace(r"= 2.5\,", r"= \,")
        .replace("answer:\n", image, 1)
    )
    report = import_content(author, PACK | {NUMERIC_FILE: text})

    assert (report["status"], report["errors"], report["warnings"]) == ("imported", 0, 3)
    assert [(issue["level"], issue["field"]) for issue in report["issues"]] == [
        ("warning", "also_tests[1]"),
        ("warning", "images"),
        ("warning", "solution_steps[2]"),
    ]


# Files that aren't what they should be


def test_an_upload_without_content_files_says_so(author: Person) -> None:
    report = import_content(author, {"readme.md": "hello"})
    assert report["status"] == "refused"
    assert "No content files" in report["issues"][0]["message"]


def test_a_small_zip_cannot_unpack_into_something_huge(
    author: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "too large" in refusal(author, {NUMERIC_FILE: "stem: " + "a" * 2_000_000})["message"]

    monkeypatch.setattr("app.services.content.sources.MAX_FILES", 3)
    report = import_content(author, PACK)
    assert report["status"] == "refused"
    assert "at most 3" in report["issues"][0]["message"]


@pytest.mark.parametrize(
    ("data", "words"),
    [
        (b"\xff\xfe\x00", "UTF-8"),
        (b"a: \x07", "character"),
        (b"", "empty"),
        (b"- 1\n- 2", "fields"),
        (b"? [a]\n: 1", "field name"),
        (b"a: 1\n---\nb: 2", "YAML"),
        (b"[" * 5000, "nested"),
    ],
)
def test_strange_files_give_an_error_not_a_crash(author: Person, data: bytes, words: str) -> None:
    assert words in refusal(author, {NUMERIC_FILE: data})["message"]


def test_a_damaged_zip_is_refused(author: Person) -> None:
    body = bytearray(zipped(PACK))
    middle = body.index(b"_concept.yaml") + 40
    body[middle : middle + 20] = b"\x00" * 20
    report = import_content(author, bytes(body))
    assert report["status"] == "refused"
    assert "zip" in report["issues"][0]["message"]
