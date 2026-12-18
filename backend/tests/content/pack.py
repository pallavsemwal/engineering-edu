"""Made-up content in the content team's format, and how to upload it."""

import io
import zipfile
from collections.abc import Mapping
from typing import Any

from tests.consenting import run_queued_jobs
from tests.databases import connect
from tests.people import Person

CONCEPT = """\
concept: PHY.TST.TORQUE_LEVER
name: Lever arm
subject: Physics
unit: Mechanics
chapter: Test chapter
prerequisites: []
misconceptions:
  - code: FULL_FORCE
    label: Uses the full force
  - code: SIN_COS_SWAP
    label: Uses cos where sin is needed
review: {status: draft, author: "", reviewer: ""}
"""

NUMERIC = r"""id: PHY-TST-TORQUE_LEVER-0001
version: 1
concept: PHY.TST.TORQUE_LEVER
also_tests: []
difficulty: 2
type: numeric
source: original
source_ref: ""
estimated_minutes: 3
stem: |
  A force of $10\,\text{N}$ acts at $30^\circ$ to a $0.5\,\text{m}$ lever. Find the torque.
answer:
  value: 2.5
  unit: N m
  tolerance: 0.01
solution_steps:
  - text: |
      Only the perpendicular part turns the lever.
    latex: |
      F_\perp = 10\sin 30^\circ = 5\,\text{N}
  - latex: |
      \tau = 0.5 \times 5 = 2.5\,\text{N m}
hints:
  nudge: |
    If you pushed along the lever, would it turn?
  principle: |
    Only the perpendicular part of the force counts.
  guided_step: |
    Work out $10\sin 30^\circ$ first.
  walkthrough: |
    Multiply the perpendicular part by the lever arm.
misconceptions:
  - code: FULL_FORCE
    wrong_answer: 5
    feedback: |
      Which part of the force turns the lever?
alternate_explanations:
  - style: analogy
    text: |
      Push a door along its face and it will not swing.
review:
  status: approved
  author: Meera Verma
  reviewer: ""
  notes: ""
"""

OPTIONS = r"""options:
  - key: A
    text: $0^\circ$
  - key: B
    text: No
  - key: C
    text: 1.50
  - key: D
    text: $90^\circ$
answer:
  keys: [D]
"""
SINGLE = (
    NUMERIC.replace("-0001", "-0002")
    .replace("type: numeric", "type: mcq_single")
    .replace("answer:\n  value: 2.5\n  unit: N m\n  tolerance: 0.01\n", OPTIONS)
    .replace("wrong_answer: 5", "wrong_answer: A")
)
MULTI = (
    SINGLE.replace("-0002", "-0003")
    .replace("type: mcq_single", "type: mcq_multi")
    .replace("keys: [D]", "keys: [B, D]")
    .replace("wrong_answer: A", "wrong_answer: [A, D]")
)

FOLDER = "content/physics/test-chapter/torque-lever/"
CONCEPT_FILE = f"{FOLDER}_concept.yaml"
NUMERIC_FILE = f"{FOLDER}PHY-TST-TORQUE_LEVER-0001.yaml"
SINGLE_FILE = f"{FOLDER}PHY-TST-TORQUE_LEVER-0002.yaml"
MULTI_FILE = f"{FOLDER}PHY-TST-TORQUE_LEVER-0003.yaml"
PACK = {CONCEPT_FILE: CONCEPT, NUMERIC_FILE: NUMERIC, SINGLE_FILE: SINGLE, MULTI_FILE: MULTI}

UPLOAD = "/v1/staff/content-imports"


def zipped(files: Mapping[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def upload(author: Person, files: Mapping[str, str | bytes] | bytes, **params: str) -> str:
    """Upload without running the job. Returns the import's ID."""
    body = files if isinstance(files, bytes) else zipped(files)
    params = {"content_set": "starter"} | params
    response = author.call("POST", UPLOAD, content=body, params=params)
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "waiting"
    import_id: str = response.json()["id"]
    return import_id


def import_content(
    author: Person, files: Mapping[str, str | bytes] | bytes, **params: str
) -> dict[str, Any]:
    """Upload, let the worker run, and return the finished report."""
    import_id = upload(author, files, **params)
    run_queued_jobs()
    report: dict[str, Any] = author.call("GET", f"{UPLOAD}/{import_id}").json()
    return report


def refusal(author: Person, changes: Mapping[str, str | bytes]) -> dict[str, Any]:
    """Import the pack with these changes. Expects exactly one error."""
    report = import_content(author, {**PACK, **changes})
    errors = [issue for issue in report["issues"] if issue["level"] == "error"]
    assert report["status"] == "refused", report
    assert len(errors) == 1, errors
    error: dict[str, Any] = errors[0]
    return error


def query(database: str, text: str) -> list[tuple[Any, ...]]:
    with connect(database) as connection:
        return connection.execute(text.encode()).fetchall()


def count(database: str, table: str) -> int:
    return len(query(database, f"SELECT 1 FROM {table}"))  # noqa: S608
