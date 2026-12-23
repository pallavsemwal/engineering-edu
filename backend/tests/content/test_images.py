"""Images in Problems: uploaded with the content, checked, kept private and shown through links."""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine

from app.core.config import settings
from app.services.content.imports import run_import
from tests.content.pack import (
    FOLDER,
    NUMERIC,
    NUMERIC_FILE,
    PACK,
    SINGLE,
    SINGLE_FILE,
    UPLOAD,
    import_content,
    query,
    refusal,
    upload,
)
from tests.content.test_approval import (
    CODE,
    FIRST,
    PROBLEMS,
    approve_all,
    decide,
    edit,
    find,
    public,
    read,
)
from tests.databases import connect
from tests.object_store import ObjectStore, object_store
from tests.people import Person, SignIn
from tests.pictures import SVG, jpg, png, svg

Files = dict[str, str | bytes]

QUESTION = """\
images:
  - file: lever.svg
    alt: A 10 N force on a lever
    placement: stem
answer:
"""
WITH_IMAGE = NUMERIC.replace("answer:\n", QUESTION, 1)
IMAGE = f"{FOLDER}lever.svg"
STAFF = "/v1/staff/content/problems"
SECOND = "PHY-TST-TORQUE_LEVER-0002"


@pytest.fixture(autouse=True)
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "images"
    monkeypatch.setattr(settings, "storage_folder", str(folder))
    return folder


def pack(image: bytes = SVG, text: str = WITH_IMAGE, name: str = "lever.svg") -> Files:
    """The usual pack, with one image in the question of the first Problem."""
    return {**PACK, NUMERIC_FILE: text.replace("lever.svg", name), f"{FOLDER}{name}": image}


def image_error(author: Person, files: Files) -> dict[str, Any]:
    """Expects exactly one error, about the first image, on its own line."""
    error = refusal(author, files)
    text = str(files[NUMERIC_FILE])
    assert (error["file"], error["field"]) == (NUMERIC_FILE, "images[1].file")
    assert "file:" in text.splitlines()[error["line"] - 1]
    return error


def open_link(
    client: TestClient, version: dict[str, Any], name: str = "lever.svg"
) -> httpx2.Response:
    """As a browser does for a picture: with the link alone, and no session."""
    response: httpx2.Response = client.get(version["image_links"][name])
    return response


# Where images can be


def test_images_can_sit_in_every_part_of_a_problem(client: TestClient, author: Person) -> None:
    hint = "  nudge: |\n    If you pushed along the lever, would it turn?\n"
    hint_with_image = """\
  nudge:
    text: |
      If you pushed along the lever, would it turn?
    image: {file: hint.png, alt: A push along the lever}
"""
    step = "    latex: |\n      F_\\perp"
    explanation = "      Push a door along its face and it will not swing.\n"
    for part in (hint, step, explanation):
        assert part in SINGLE
    text = (
        SINGLE.replace("options:\n", QUESTION.replace("answer:", "options:"), 1)
        .replace("text: No\n", "text: No\n    image: {file: option.png, alt: No push}\n")
        .replace(step, "    image: {file: step.jpg, alt: Two parts}\n" + step)
        .replace(hint, hint_with_image)
        .replace(explanation, explanation + "    image: {file: door.svg, alt: A door}\n")
    )
    images = {
        "lever.svg": (SVG, "image/svg+xml"),
        "option.png": (png(2), "image/png"),
        "step.jpg": (jpg(), "image/jpeg"),
        "hint.png": (png(3), "image/png"),
        "door.svg": (svg("<rect/>"), "image/svg+xml"),
    }
    files = (
        PACK | {SINGLE_FILE: text} | {f"{FOLDER}{name}": data for name, (data, _) in images.items()}
    )

    report = import_content(author, files)

    assert (report["status"], report["warnings"]) == ("imported", 0), report
    problem = find(author, SECOND)
    assert set(problem["image_links"]) == set(images)
    for name, (data, kind) in images.items():
        shown = open_link(client, problem, name)
        assert (shown.status_code, shown.content) == (200, data)
        assert shown.headers["content-type"] == kind
    content = problem["content"]
    assert content["images"] == [
        {"file": "lever.svg", "alt": "A 10 N force on a lever", "placement": "stem"}
    ]
    assert content["options"][1]["image"] == {"file": "option.png", "alt": "No push"}
    assert content["solution_steps"][0]["image"] == {"file": "step.jpg", "alt": "Two parts"}
    assert content["hints"]["nudge"] == {
        "text": "If you pushed along the lever, would it turn?",
        "image": {"file": "hint.png", "alt": "A push along the lever"},
    }
    assert content["alternate_explanations"][0]["image"] == {"file": "door.svg", "alt": "A door"}
    # A Hint with no image is still plain text.
    assert content["hints"]["principle"] == "Only the perpendicular part of the force counts."


def test_the_same_file_name_in_two_folders_is_two_images(
    client: TestClient, author: Person
) -> None:
    other = "content/physics/test-chapter/more/"
    second = SINGLE.replace("options:\n", QUESTION.replace("answer:", "options:"), 1)
    files = pack() | {f"{other}{SECOND}.yaml": second, f"{other}lever.svg": svg("<circle/>")}
    del files[SINGLE_FILE]

    assert import_content(author, files)["status"] == "imported"

    assert open_link(client, find(author, FIRST)).content == SVG
    assert open_link(client, find(author, SECOND)).content == svg("<circle/>")


def test_an_image_for_one_hint_or_step_must_sit_inside_it(author: Person) -> None:
    """Listed at the top, nobody could tell which Hint it gives away."""
    files = pack(text=WITH_IMAGE.replace("placement: stem", "placement: hint"))
    error = refusal(author, files)
    assert error["field"] == "images[1].placement"
    assert "inside" in error["message"]


def test_the_question_shows_only_its_own_images() -> None:
    """What a student may see before asking for help. Attempts (#24) use this for their links."""
    from app.services.content.images import question_images

    def image(name: str) -> dict[str, str]:
        return {"file": f"{name}.svg", "alt": name}

    content = {
        "images": [image("stem") | {"placement": "stem"}],
        "options": [{"key": "A", "text": "1", "image": image("option")}],
        "solution_steps": [{"text": "x", "latex": "", "image": image("step")}],
        "hints": {"nudge": {"text": "x", "image": image("hint")}, "principle": "y"},
        "alternate_explanations": [{"text": "x", "image": image("explanation")}],
    }
    assert question_images(content) == {"stem.svg", "option.svg"}
    del content["options"]  # a numerical Problem has none
    assert question_images(content) == {"stem.svg"}


# What authors get wrong


def test_a_missing_image_file_is_an_error(author: Person) -> None:
    files = pack()
    del files[IMAGE]
    message = image_error(author, files)["message"]
    assert "lever.svg" in message
    assert "folder" in message


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ("    alt: A 10 N force on a lever\n", "", "images[1].alt"),
        ("alt: A 10 N force on a lever", 'alt: " "', "images[1].alt"),
    ],
    ids=["missing", "blank"],
)
def test_every_image_needs_alt_text(author: Person, old: str, new: str, field: str) -> None:
    error = refusal(author, pack(text=WITH_IMAGE.replace(old, new)))
    assert error["field"] == field
    assert "describe" in error["message"].lower()


@pytest.mark.parametrize(
    ("name", "data", "words"),
    [
        ("lever.gif", b"GIF89a", "SVG, PNG or JPG"),
        ("lever.png", b"GIF89a", "isn't a PNG"),
        ("lever.png", jpg(), "isn't a PNG"),
        ("lever.jpg", png(), "isn't a JPG"),
        ("lever.svg", png(), "isn't an SVG"),
        ("lever.svg", b"<html xmlns='http://www.w3.org/1999/xhtml'/>", "isn't an SVG"),
        ("lever.svg", SVG.replace(b"</svg>", b""), "isn't an SVG"),
        ("lever.svg", b'<?xml version="1.0" encoding="UTF-7"?>' + SVG, "isn't an SVG"),
        ("lever.svg", b'<?xml version="1.0" encoding="made-up"?>' + SVG, "isn't an SVG"),
        ("lever.png", png()[:20], "damaged"),
        ("lever.jpg", jpg()[:8], "damaged"),
        ("lever.png", b"", "empty"),
    ],
)
def test_the_wrong_format_is_an_error(author: Person, name: str, data: bytes, words: str) -> None:
    assert words in image_error(author, pack(data, name=name))["message"]


@pytest.mark.parametrize("name", ["Lever 30.svg", "../lever.svg", "a/lever.svg", "lever_1.svg"])
def test_image_names_are_simple(author: Person, name: str) -> None:
    files: Files = {**PACK, NUMERIC_FILE: WITH_IMAGE.replace("lever.svg", name), IMAGE: SVG}
    assert "lowercase letters, digits and dashes" in image_error(author, files)["message"]


def test_images_that_are_too_large_are_errors(author: Person) -> None:
    heavy = svg(f"<desc>{'a' * 500 * 1024}</desc>")
    assert "500 KB" in image_error(author, pack(heavy))["message"]
    for name, data in (("lever.png", png(1601)), ("lever.jpg", jpg(1601))):
        message = image_error(author, pack(data, name=name))["message"]
        assert "1601" in message
        assert "1600" in message


def test_the_largest_allowed_images_import(author: Person) -> None:
    empty = len(svg("<desc></desc>"))
    exactly = svg(f"<desc>{'a' * (500 * 1024 - empty)}</desc>")  # more than a YAML file may be
    assert import_content(author, pack(exactly))["status"] == "imported"
    wide = pack(png(1600), name="lever.png")
    assert import_content(author, wide)["status"] == "imported"


def test_every_wrong_image_is_reported_and_nothing_is_kept(
    author: Person, database: str, storage: Path
) -> None:
    more = "  - {file: gone.svg, alt: Gone, placement: stem}\nanswer:\n"
    text = WITH_IMAGE.replace("answer:\n", more, 1).replace("lever.svg", "lever.gif")
    good = SINGLE.replace("text: No\n", "text: No\n    image: {file: good.svg, alt: Good}\n")
    files: Files = {
        **PACK,
        NUMERIC_FILE: text,
        f"{FOLDER}lever.gif": b"GIF89a",
        SINGLE_FILE: good,
        f"{FOLDER}good.svg": SVG,
    }

    report = import_content(author, files)

    assert report["status"] == "refused"
    assert [issue["field"] for issue in report["issues"]] == ["images[1].file", "images[2].file"]
    assert query(database, "SELECT 1 FROM problems") == []
    assert [path for path in storage.rglob("*") if path.is_file()] == []


# SVG files can hold more than pictures


UNSAFE = {
    "script": svg("<script>alert(1)</script>"),
    "script in capitals": svg("<SCRIPT>alert(1)</SCRIPT>"),
    "script as web page code": svg(
        '<x:script xmlns:x="http://www.w3.org/1999/xhtml">alert(1)</x:script>'
    ),
    "runs when loaded": svg("", 'onload="alert(1)"'),
    "runs when clicked": svg('<rect onclick="alert(1)"/>'),
    "link that runs": svg('<a href="javascript:alert(1)"><rect/></a>'),
    "old link that runs": svg(
        '<a xlink:href="java&#10;script:alert(1)"><rect/></a>',
        'xmlns:xlink="http://www.w3.org/1999/xlink"',
    ),
    "link made by an animation": svg(
        '<a><animate attributeName="href" values="javascript:alert(1)"/><rect/></a>'
    ),
    "web page inside": svg("<foreignObject><p>Hello</p></foreignObject>"),
    "picture from another site": svg('<image href="https://example.com/a.png"/>'),
    "picture hidden inside": svg('<image href="data:image/svg+xml;base64,PHN2Zy8+"/>'),
    "shape from another site": svg('<use href="https://example.com/a.svg#b"/>'),
    "style from another site": svg("<style>@import 'https://example.com/a.css';</style>"),
    "hidden style from another site": svg(r"<style>@\69mport 'https://example.com/a.css';</style>"),
    "fill from another site": svg('<rect fill="url(https://example.com/a.svg#b)"/>'),
    "style on a shape": svg('<rect style="fill: url(//example.com/a.svg#b)"/>'),
    "style file": b'<?xml-stylesheet href="https://example.com/a.css"?>' + SVG,
    "text that grows without end": b'<!DOCTYPE svg [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>'
    + svg("<text>&b;</text>"),
    "file from the server": b'<!DOCTYPE svg [<!ENTITY a SYSTEM "file:///etc/passwd">]>'
    + svg("<text>&a;</text>"),
}


@pytest.mark.parametrize("data", UNSAFE.values(), ids=UNSAFE)
def test_an_svg_that_can_do_more_than_draw_is_refused(author: Person, data: bytes) -> None:
    message = image_error(author, pack(data))["message"]
    assert "can't be used in an SVG" in message
    assert "example.com" not in message


def test_ordinary_drawings_from_drawing_tools_import(client: TestClient, author: Person) -> None:
    """What Inkscape, Illustrator and Matplotlib really write around a drawing."""
    drawing = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
<!-- Created with Inkscape -->
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
     xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
     xmlns:cc="http://creativecommons.org/ns#" xmlns:dc="http://purl.org/dc/elements/1.1/"
     width="200" height="80" viewBox="0 0 200 80" inkscape:version="1.3" xml:space="preserve">
  <title>Lever</title>
  <metadata><rdf:RDF><cc:Work rdf:about=""><dc:title>Lever</dc:title></cc:Work></rdf:RDF></metadata>
  <sodipodi:namedview pagecolor="#ffffff" inkscape:zoom="1"/>
  <defs>
    <style type="text/css">.thin { stroke: #000; stroke-width: 1 } *{stroke-linejoin: round}</style>
    <marker id="arrow" orient="auto"><path d="M0,0 L4,2 L0,4 z"/></marker>
    <clipPath id="clip"><rect width="200" height="80"/></clipPath>
    <linearGradient id="grey"><stop offset="0" stop-color="#999"/></linearGradient>
    <path id="letter" d="M0 0 L5 5"/>
  </defs>
  <g inkscape:label="Layer 1" inkscape:groupmode="layer" clip-path="url(#clip)">
    <line class="thin" x1="20" y1="60" x2="180" y2="60" marker-end="url(#arrow)"/>
    <rect style="fill:url(#grey);opacity:0.5" width="10" height="10"/>
    <use xlink:href="#letter" transform="translate(5 5)"/>
    <text x="10" y="20" font-family="sans-serif">F<tspan dy="3">&#8869;</tspan></text>
  </g>
</svg>
"""
    report = import_content(author, pack(drawing))
    assert report["status"] == "imported", report
    assert open_link(client, find(author, FIRST)).content == drawing


def test_an_image_opened_by_itself_still_cannot_run_anything(
    client: TestClient, author: Person
) -> None:
    """A second defence, in case something unsafe ever gets past the checks."""
    import_content(author, pack())
    headers = open_link(client, find(author, FIRST)).headers
    policy = headers["content-security-policy"]
    assert "default-src 'none'" in policy
    assert "sandbox" in policy
    assert headers["x-content-type-options"] == "nosniff"


# Links


def test_a_link_stops_working(
    client: TestClient, author: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    import_content(author, pack())
    assert settings.image_link_minutes <= 15
    fresh = find(author, FIRST)
    monkeypatch.setattr(settings, "image_link_minutes", 0)
    old = find(author, FIRST)

    assert open_link(client, fresh).status_code == 200
    expired = open_link(client, old)
    assert expired.status_code == 403
    assert expired.content != SVG
    assert "expired" in expired.json()["message"]


def test_a_link_opens_only_its_own_image(client: TestClient, author: Person) -> None:
    second = SINGLE.replace("text: No\n", "text: No\n    image: {file: b.png, alt: B}\n")
    import_content(author, pack() | {SINGLE_FILE: second, f"{FOLDER}b.png": png()})
    mine = urlsplit(find(author, FIRST)["image_links"]["lever.svg"])
    other = urlsplit(find(author, SECOND)["image_links"]["b.png"])

    assert client.get(f"{other.path}?{other.query}").status_code == 200
    for address in (other.path, f"{other.path}?{mine.query}", f"{mine.path}?{mine.query}0"):
        assert client.get(address).status_code == 403, address


def test_only_staff_get_links_to_a_draft(author: Person, person: SignIn) -> None:
    import_content(author, pack())
    problem = find(author, FIRST)
    student = person("Asha", age=19)
    refused = student.call("GET", f"/v1/staff/content/problems/{problem['id']}")
    assert refused.status_code == 403
    assert "image_links" not in refused.text


# Changing images


def test_uploading_the_same_image_again_changes_nothing(author: Person) -> None:
    import_content(author, pack())
    before = find(author, FIRST)
    assert import_content(author, pack())["problems"]["unchanged"] == 3
    assert find(author, FIRST)["updated_at"] == before["updated_at"]


def test_a_changed_image_updates_the_draft(
    client: TestClient, author: Person, approver: Person
) -> None:
    """Only the picture changes, not a word of the YAML."""
    import_content(author, pack())
    decide(approver, "concepts", find(approver, CODE, "concepts"))
    seen = find(approver, FIRST)

    report = import_content(author, pack(svg("<circle/>")))

    assert report["problems"] == {"created": 0, "updated": 1, "unchanged": 2}
    assert open_link(client, find(author, FIRST)).content == svg("<circle/>")
    # The Approver was looking at the old picture, so they must look again.
    assert decide(approver, "problems", seen).status_code == 409


def test_a_changed_image_on_an_approved_problem_needs_a_new_version(
    client: TestClient, author: Person, approver: Person
) -> None:
    import_content(author, pack())
    problem = find(approver, FIRST)
    approve_all(approver)

    refused = refusal(author, pack(svg("<circle/>")))
    assert (refused["field"], "Add 1" in refused["message"]) == ("version", True)

    newer = WITH_IMAGE.replace("version: 1", "version: 2")
    assert import_content(author, pack(svg("<circle/>"), newer))["status"] == "imported"
    draft = find(author, FIRST)
    assert (draft["version"], draft["status"]) == (2, "draft")
    assert open_link(client, draft).content == svg("<circle/>")
    # What students see, and past Attempts, keep the picture that was approved.
    approved = read(approver, "problems", problem["id"])
    assert approved["status"] == "approved"
    assert open_link(client, approved).content == SVG


def test_editing_keeps_the_images(client: TestClient, author: Person, approver: Person) -> None:
    import_content(author, pack())
    problem = find(author, FIRST)
    image = problem["content"]["images"][0]

    changed = edit(author, "problems", problem, images=[image | {"alt": "Better words"}]).json()

    assert changed["content"]["images"][0]["alt"] == "Better words"
    assert open_link(client, changed).content == SVG

    approve_all(approver)
    live = read(author, "problems", problem["id"])
    draft = edit(author, "problems", live, difficulty=5).json()
    assert (draft["version"], draft["status"]) == (2, "draft")
    assert open_link(client, draft).content == SVG


def test_an_edit_cannot_name_an_image_that_was_never_uploaded(author: Person) -> None:
    import_content(author, pack())
    problem = find(author, FIRST)
    image = problem["content"]["images"][0]
    refused = edit(author, "problems", problem, images=[image | {"file": "other.svg"}])
    assert refused.status_code == 422
    assert "other.svg" in refused.json()["message"]


# Approving


def test_a_problem_with_an_image_can_be_approved(
    client: TestClient, author: Person, approver: Person
) -> None:
    import_content(author, pack())
    approve_all(approver)
    assert [problem["code"] for problem in public(client, PROBLEMS)][0] == FIRST
    page = client.get(PROBLEMS).text
    assert "lever.svg" not in page
    assert "image" not in page


def test_a_draft_from_before_images_worked_needs_them_first(
    author: Person, approver: Person, database: str
) -> None:
    """Drafts imported until now have the image's name, but not the image."""
    import_content(author, pack())
    with connect(database) as connection:
        connection.execute("UPDATE problem_versions SET images = '{}'")
    decide(approver, "concepts", find(approver, CODE, "concepts"))
    problem = find(approver, FIRST)
    assert problem["image_links"] == {}

    refused = decide(approver, "problems", problem)

    assert refused.status_code == 409
    assert "lever.svg" in refused.json()["message"]
    # Uploading it all again fills them in, though the YAML is the same.
    assert import_content(author, pack())["problems"]["updated"] == 1
    assert decide(approver, "problems", find(approver, FIRST)).status_code == 204


# Students


def test_a_student_sees_only_the_images_of_the_question(
    client: TestClient, author: Person, approver: Person, student: Person
) -> None:
    text = (
        SINGLE.replace("version: 1", "version: 2")
        .replace("options:\n", QUESTION.replace("answer:", "options:"), 1)
        .replace("text: No\n", "text: No\n    image: {file: option.png, alt: No push}\n")
        .replace("  - latex:", "  - image: {file: secret.svg, alt: The answer is 90}\n    latex:")
    )
    files: Files = {
        **PACK,
        SINGLE_FILE: text,
        IMAGE: SVG,
        f"{FOLDER}option.png": png(),
        f"{FOLDER}secret.svg": svg("<rect/>"),
    }
    assert import_content(author, files)["status"] == "imported"
    approve_all(approver)
    path = f"/v1/staff/concepts/{CODE}/free"
    assert approver.call("PUT", path, json={"free": True}).status_code == 204

    opened = student.call("POST", "/v1/student/attempts", json={"problem": SECOND})

    assert opened.status_code == 200, opened.text
    problem = opened.json()["problem"]
    [question] = problem["images"]
    option = problem["options"][1]["image"]
    assert (question["alt"], option["alt"]) == ("A 10 N force on a lever", "No push")
    assert client.get(question["link"]).content == SVG
    assert client.get(option["link"]).content == png()
    assert [each["image"] for each in problem["options"]].count(None) == 3
    # Neither the image nor its words, which would give the answer away.
    problems = author.call("GET", STAFF, params={"status": "approved"}).json()["items"]
    [approved] = [item for item in problems if item["code"] == SECOND]
    hidden = read(author, "problems", approved["id"])["image_links"]["secret.svg"]
    for secret in ("secret", "The answer is 90", urlsplit(hidden).path):
        assert secret not in opened.text


def test_images_in_hints_and_steps_come_only_when_unlocked(
    client: TestClient, author: Person, approver: Person, student: Person
) -> None:
    nudge = "  nudge: |\n    If you pushed along the lever, would it turn?\n"
    assert nudge in NUMERIC
    text = NUMERIC.replace(
        nudge, "  nudge:\n    text: Would it turn?\n    image: {file: hint.png, alt: A push}\n"
    ).replace("  - latex:", "  - image: {file: step.svg, alt: The last step}\n    latex:")
    files: Files = {
        **PACK,
        NUMERIC_FILE: text,
        f"{FOLDER}hint.png": png(),
        f"{FOLDER}step.svg": SVG,
    }
    assert import_content(author, files)["status"] == "imported"
    approve_all(approver)
    path = f"/v1/staff/concepts/{CODE}/free"
    assert approver.call("PUT", path, json={"free": True}).status_code == 204
    opened = student.call("POST", "/v1/student/attempts", json={"problem": FIRST})
    attempt = f"/v1/student/attempts/{opened.json()['id']}"
    locked = opened.text + student.call("POST", f"{attempt}/solution").text
    for secret in ("A push", "The last step", "/v1/images/"):
        assert secret not in locked

    hint = student.call("PUT", f"{attempt}/hints/1").json()

    assert (hint["text"], hint["image"]["alt"]) == ("Would it turn?", "A push")
    assert client.get(hint["image"]["link"]).content == png()
    resumed = student.call("GET", attempt)
    assert resumed.json()["hints"][0]["image"]["alt"] == "A push"
    assert "The last step" not in resumed.text
    second = student.call("PUT", f"{attempt}/hints/2").json()
    assert second["image"] is None

    body = {"request_id": str(uuid.uuid4()), "number": 2.5}
    assert student.call("POST", f"{attempt}/answers", json=body).json()["result"] == "correct"
    steps = student.call("POST", f"{attempt}/solution").json()["steps"]
    assert steps[0]["image"] is None
    assert steps[1]["image"]["alt"] == "The last step"
    assert client.get(steps[1]["image"]["link"]).content == SVG


# Another place to keep the files


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> Iterator[ObjectStore]:
    """Keep files in a storage service, as we will outside local development."""
    with object_store() as store:
        monkeypatch.setattr(settings, "storage", "s3")
        monkeypatch.setattr(settings, "storage_bucket", "content")
        monkeypatch.setattr(settings, "storage_endpoint", store.address)
        monkeypatch.setattr(settings, "storage_region", "ap-south-1")
        monkeypatch.setattr(settings, "storage_access_key", "test")
        monkeypatch.setattr(settings, "storage_secret_key", SecretStr("test"))
        yield store


def test_a_setting_moves_the_files_to_a_storage_service(
    author: Person, bucket: ObjectStore, storage: Path
) -> None:
    assert import_content(author, pack())["status"] == "imported"

    [(path, stored)] = bucket.files.items()
    assert path.startswith("/content/")
    assert stored == ("image/svg+xml", SVG)
    assert not storage.exists()
    link = find(author, FIRST)["image_links"]["lever.svg"]
    assert link.startswith(f"{bucket.address}{path}?")
    # The service itself refuses it after this many seconds.
    assert parse_qs(urlsplit(link).query)["X-Amz-Expires"] == [
        str(settings.image_link_minutes * 60)
    ]
    assert httpx.get(link).content == SVG


def test_an_import_waits_for_storage_that_is_down(
    author: Person,
    engine: Engine,
    bucket: ObjectStore,
    closed_port: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import_id = upload(author, pack())
    with monkeypatch.context() as patch:
        patch.setattr(settings, "storage_endpoint", f"http://127.0.0.1:{closed_port}")
        with pytest.raises(Exception, match=r".+"):
            run_import(engine, uuid.UUID(import_id))
    assert author.call("GET", f"{UPLOAD}/{import_id}").json()["status"] == "failed"

    run_import(engine, uuid.UUID(import_id))
    assert author.call("GET", f"{UPLOAD}/{import_id}").json()["status"] == "imported"
    assert len(bucket.files) == 1
