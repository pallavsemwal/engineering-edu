"""What an upload turns into. Through the API, the real queue and Postgres."""

import json
import uuid
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.core.config import settings
from app.services.content import sources
from app.services.content.imports import run_import
from tests.consenting import run_queued_jobs
from tests.content.pack import (
    CONCEPT,
    CONCEPT_FILE,
    FOLDER,
    NUMERIC,
    NUMERIC_FILE,
    PACK,
    UPLOAD,
    count,
    import_content,
    query,
    upload,
    zipped,
)
from tests.databases import connect
from tests.people import Person, SignIn

CHAPTER = (
    Path(__file__).resolve().parents[3]
    / "docs/content/physics/rotational-motion-content/content/physics/rotational-mechanics"
)


def test_imports_concepts_and_every_type_of_problem_as_drafts(
    author: Person, database: str
) -> None:
    report = import_content(author, PACK)

    assert (report["status"], report["issues"]) == ("imported", [])
    assert report["concepts"] == {"created": 1, "updated": 0, "unchanged": 0}
    assert report["problems"] == {"created": 3, "updated": 0, "unchanged": 0}
    place = ("Physics", "Mechanics", "Test chapter", "PHY.TST.TORQUE_LEVER")
    assert query(
        database,
        """SELECT s.name, u.name, c.name, k.code, p.code, v.type, v.status, v.version, t.name
        FROM problem_versions v JOIN problems p ON p.id = v.problem_id
        JOIN content_sets t ON t.id = p.content_set_id
        JOIN concepts k ON k.code = p.concept_code JOIN chapters c ON c.code = k.chapter_code
        JOIN units u ON u.id = c.unit_id JOIN subjects s ON s.code = u.subject_code
        ORDER BY p.code""",
    ) == [
        (*place, "PHY-TST-TORQUE_LEVER-0001", "numeric", "draft", 1, "starter"),
        (*place, "PHY-TST-TORQUE_LEVER-0002", "mcq_single", "draft", 1, "starter"),
        (*place, "PHY-TST-TORQUE_LEVER-0003", "mcq_multi", "draft", 1, "starter"),
    ]


def test_keeps_the_content_exactly_as_written(author: Person, database: str) -> None:
    import_content(author, PACK)
    numeric, single, multi = (
        row[0]
        for row in query(
            database,
            "SELECT content FROM problem_versions v JOIN problems p ON p.id = v.problem_id"
            " ORDER BY code",
        )
    )

    assert numeric["answer"] == {"value": 2.5, "unit": "N m", "tolerance": 0.01}
    assert numeric["hints"].keys() == {"nudge", "principle", "guided_step", "walkthrough"}
    assert numeric["solution_steps"][1]["latex"] == r"\tau = 0.5 \times 5 = 2.5\,\text{N m}"
    assert numeric["misconceptions"][0]["wrong_answer"] == 5
    # YAML tools usually turn these into false and 1.5
    assert [option["text"] for option in single["options"]][1:3] == ["No", "1.50"]
    assert multi["answer"] == {"keys": ["B", "D"]}
    assert multi["misconceptions"][0]["wrong_answer"] == ["A", "D"]


def test_names_in_the_files_are_not_kept(author: Person, database: str) -> None:
    """We record who uploaded, by account ID. Names in files are never saved."""
    import_content(author, PACK)

    imports = query(database, "SELECT archive, uploaded_by::text FROM content_imports")
    assert imports == [(None, author.id)]
    assert "Meera" not in str(query(database, "SELECT content FROM problem_versions"))
    makers = query(database, "SELECT DISTINCT created_by::text FROM problem_versions")
    assert makers == [(author.id,)]


def test_all_39_rotational_motion_concepts_import(author: Person, database: str) -> None:
    files = {
        f"content/physics/rotational-mechanics/{path.parent.name}/{path.name}": path.read_bytes()
        for path in CHAPTER.glob("*/_concept.yaml")
    }
    assert len(files) == 39

    report = import_content(author, files)

    assert report["status"] == "imported", report["issues"]
    assert report["concepts"]["created"] == 39
    assert query(
        database, "SELECT c.code, c.name, u.name FROM chapters c JOIN units u ON u.id = c.unit_id"
    ) == [("PHY.ROT", "System of Particles and Rotational Motion", "Mechanics")]
    # Prerequisites from Chapters that have no files yet
    assert {issue["level"] for issue in report["issues"]} == {"warning"}
    missing = {issue["message"].split()[0] for issue in report["issues"]}
    assert len(missing) == 12
    assert "PHY.LOM.NEWTON_LAWS" in missing


def test_a_whole_pack_can_be_zipped_templates_and_all(author: Person) -> None:
    """Only the content folder counts. Computers add files of their own, too."""
    files = {f"my-pack/{name}": text for name, text in PACK.items()} | {
        "my-pack/templates/_concept.yaml": "not: content",
        f"my-pack/{FOLDER}.DS_Store": "x",
        f"my-pack/{FOLDER}notes.md": "x",
        f"__MACOSX/my-pack/{FOLDER}._concept.yaml": "x",
    }
    report = import_content(author, files)
    assert (report["status"], report["problems"]["created"]) == ("imported", 3)


# Importing again


def test_importing_the_same_files_again_creates_nothing(author: Person, database: str) -> None:
    import_content(author, PACK)
    before = query(database, "SELECT id, updated_at FROM problem_versions ORDER BY id")

    report = import_content(author, PACK)

    assert report["concepts"] == {"created": 0, "updated": 0, "unchanged": 1}
    assert report["problems"] == {"created": 0, "updated": 0, "unchanged": 3}
    assert query(database, "SELECT id, updated_at FROM problem_versions ORDER BY id") == before
    assert count(database, "concept_versions") == 1


def test_a_changed_file_updates_the_draft(author: Person, database: str) -> None:
    import_content(author, PACK)

    changed = PACK | {
        NUMERIC_FILE: NUMERIC.replace("difficulty: 2", "difficulty: 4"),
        CONCEPT_FILE: CONCEPT.replace("Lever arm", "The lever arm"),
    }
    report = import_content(author, changed)

    assert report["concepts"] == {"created": 0, "updated": 1, "unchanged": 0}
    assert report["problems"] == {"created": 0, "updated": 1, "unchanged": 2}
    assert count(database, "problem_versions") == 3
    assert (4,) in query(database, "SELECT difficulty FROM problem_versions")


def test_changing_approved_content_needs_a_new_version(author: Person, database: str) -> None:
    import_content(author, PACK)
    with connect(database) as connection:  # approving arrives with #16
        connection.execute("UPDATE problem_versions SET status = 'approved'")
        connection.execute("UPDATE concept_versions SET status = 'approved'")
    assert import_content(author, PACK)["problems"]["unchanged"] == 3

    harder = NUMERIC.replace("difficulty: 2", "difficulty: 4")
    report = import_content(author, PACK | {NUMERIC_FILE: harder})
    assert report["status"] == "refused"
    [issue] = report["issues"]
    assert (issue["file"], issue["field"], issue["line"]) == (NUMERIC_FILE, "version", 2)
    assert "Add 1" in issue["message"]

    files = {
        CONCEPT_FILE: CONCEPT.replace("Lever arm", "The lever arm"),
        NUMERIC_FILE: harder.replace("version: 1", "version: 2"),
    }
    assert import_content(author, files)["status"] == "imported"
    problems = query(
        database,
        "SELECT version, status, difficulty FROM problem_versions v JOIN problems p"
        " ON p.id = v.problem_id WHERE code LIKE '%0001' ORDER BY version",
    )
    assert problems == [(1, "approved", 2), (2, "draft", 4)]
    concepts = query(database, "SELECT version, status FROM concept_versions ORDER BY version")
    assert concepts == [(1, "approved"), (2, "draft")]

    back = import_content(author, {NUMERIC_FILE: NUMERIC})
    assert (back["status"], back["issues"][0]["field"]) == ("refused", "version")


def test_two_sets_hold_different_content_for_the_same_concept(
    author: Person, database: str
) -> None:
    import_content(author, PACK)
    other = {
        CONCEPT_FILE: CONCEPT.replace("Lever arm", "A better name"),
        NUMERIC_FILE: NUMERIC.replace("difficulty: 2", "difficulty: 5"),
    }
    report = import_content(author, other, content_set="regenerated-v1")

    assert report["problems"] == {"created": 1, "updated": 0, "unchanged": 0}
    assert count(database, "concepts") == 1
    names = query(
        database,
        "SELECT t.name, v.content->>'name' FROM concept_versions v"
        " JOIN content_sets t ON t.id = v.content_set_id ORDER BY 1",
    )
    assert names == [("regenerated-v1", "A better name"), ("starter", "Lever arm")]


def test_running_one_import_several_times_at_once_is_safe(
    author: Person, engine: Engine, database: str
) -> None:
    import_id = uuid.UUID(upload(author, PACK))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda _: run_import(engine, import_id), range(3)))
    run_queued_jobs()
    run_import(engine, uuid.uuid4())  # unknown

    assert count(database, "problem_versions") == 3


def test_several_uploads_into_one_set_at_once(
    author: Person, engine: Engine, database: str
) -> None:
    ids = [uuid.UUID(upload(author, PACK)) for _ in range(3)]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda import_id: run_import(engine, import_id), ids))

    assert count(database, "problem_versions") == 3
    assert query(database, "SELECT DISTINCT status FROM content_imports") == [("imported",)]


def test_a_chapter_keeps_its_first_name_and_unit(author: Person, database: str) -> None:
    import_content(author, PACK)
    renamed = CONCEPT.replace("Test chapter", "Other name").replace("Mechanics", "Waves")

    report = import_content(author, PACK | {CONCEPT_FILE: renamed})

    assert report["status"] == "imported"
    warned = {(issue["level"], issue["field"]) for issue in report["issues"]}
    assert warned == {("warning", "chapter"), ("warning", "unit")}
    assert query(database, "SELECT name FROM chapters") == [("Test chapter",)]
    assert query(database, "SELECT name FROM units") == [("Mechanics",)]


# Other sources


def test_a_new_source_needs_only_a_converter(
    author: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    def from_json(files: Mapping[str, bytes]) -> Iterator[sources.Document]:
        for name, data in files.items():
            yield sources.Document(file=name, kind="concept", data=json.loads(data))

    monkeypatch.setitem(sources.SOURCES, "old-bank", from_json)
    concept = {
        "concept": "PHY.TST.BANK",
        "name": "From the bank",
        "subject": "Physics",
        "unit": "Mechanics",
        "chapter": "Test chapter",
        "prerequisites": [],
        "misconceptions": [{"code": "A", "label": "a"}, {"code": "B", "label": "b"}],
        "review": {"status": "draft"},
    }

    report = import_content(author, {"bank.json": json.dumps(concept)}, source="old-bank")
    assert (report["status"], report["concepts"]["created"]) == ("imported", 1)

    del concept["name"]
    report = import_content(author, {"bank.json": json.dumps(concept)}, source="old-bank")
    [issue] = report["issues"]
    assert (issue["file"], issue["field"], issue["line"]) == ("bank.json", "name", None)


# Uploading


def send(person: Person, body: bytes, **params: str) -> int:
    params = {"content_set": "starter"} | params
    return person.call("POST", UPLOAD, content=body, params=params).status_code


def test_refuses_what_is_not_an_upload(author: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    good = zipped(PACK)
    assert send(author, b"not a zip") == 422
    assert send(author, good, content_set="Bad name!") == 422
    assert send(author, good, source="unknown") == 422
    assert send(author, good, unit=" ") == 422
    monkeypatch.setattr(settings, "content_upload_max_mb", 0.0001)
    assert send(author, good) == 413


def test_only_authors_import(client: TestClient, person: SignIn, author: Person) -> None:
    approver = person("Approver")
    with connect(settings.database_url) as connection:
        connection.execute(
            "INSERT INTO staff_roles (account_id, role) VALUES (%s, 'approver')", (approver.id,)
        )
    assert send(approver, zipped(PACK)) == 403
    assert client.post(UPLOAD, content=b"x").status_code == 401
    assert author.call("GET", f"{UPLOAD}/{uuid.uuid4()}").status_code == 404


def test_if_we_fail_the_report_says_so_and_a_retry_can_finish(
    author: Person, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    import_id = upload(author, PACK)

    def broken(files: Mapping[str, bytes]) -> Iterator[sources.Document]:
        raise RuntimeError("our bug")

    with monkeypatch.context() as patch:
        patch.setitem(sources.SOURCES, "content-pack", broken)
        with pytest.raises(RuntimeError):
            run_import(engine, uuid.UUID(import_id))
    assert author.call("GET", f"{UPLOAD}/{import_id}").json()["status"] == "failed"

    run_import(engine, uuid.UUID(import_id))
    assert author.call("GET", f"{UPLOAD}/{import_id}").json()["status"] == "imported"
