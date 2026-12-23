"""From draft to the public catalogue, through the API."""

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.content.pack import (
    CONCEPT,
    CONCEPT_FILE,
    NUMERIC,
    NUMERIC_FILE,
    PACK,
    import_content,
    query,
)
from tests.databases import connect
from tests.people import Person, SignIn
from tests.query_count import expect_queries

CODE = "PHY.TST.TORQUE_LEVER"
FIRST = "PHY-TST-TORQUE_LEVER-0001"
STAFF = "/v1/staff/content"
LIVE = f"/v1/staff/concepts/{CODE}/live-set"
PROBLEMS = f"/v1/catalogue/concepts/{CODE}/problems"


@pytest.fixture
def approver(person: SignIn, database: str) -> Person:
    approver = person("Meera Approver")
    with connect(database) as connection:
        connection.execute(
            "INSERT INTO staff_roles (account_id, role) VALUES (%s, 'approver')", (approver.id,)
        )
    return approver


def drafts(staff: Person, kind: str = "problems", **params: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = staff.call("GET", f"{STAFF}/{kind}", params=params).json()[
        "items"
    ]
    return items


def read(staff: Person, kind: str, version_id: str) -> dict[str, Any]:
    body: dict[str, Any] = staff.call("GET", f"{STAFF}/{kind}/{version_id}").json()
    return body


def find(staff: Person, code: str, kind: str = "problems") -> dict[str, Any]:
    """The draft with this code, in full."""
    [found] = [item for item in drafts(staff, kind) if item["code"] == code]
    return read(staff, kind, found["id"])


def decide(
    staff: Person, kind: str, version: dict[str, Any], decision: str = "approve", **body: str
) -> Response:
    path = f"{STAFF}/{kind}/{version['id']}/{decision}"
    return staff.call("POST", path, json={"updated_at": version["updated_at"], **body})


def edit(staff: Person, kind: str, version: dict[str, Any], **changes: Any) -> Response:
    body = {"updated_at": version["updated_at"], "content": version["content"] | changes}
    return staff.call("PUT", f"{STAFF}/{kind}/{version['id']}", json=body)


def approve_all(staff: Person) -> None:
    for kind in ("concepts", "problems"):
        for item in drafts(staff, kind):
            response = decide(staff, kind, item)
            assert response.status_code == 204, response.text


def public(client: TestClient, path: str, **params: Any) -> list[dict[str, Any]]:
    """What anyone sees, without signing in."""
    response = client.get(path, params=params)
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


# Approving


def test_approved_content_appears_in_the_catalogue(
    client: TestClient, author: Person, approver: Person
) -> None:
    import_content(author, PACK)
    assert public(client, "/v1/catalogue/chapters") == []

    approve_all(approver)

    assert public(client, "/v1/catalogue/chapters") == [
        {
            "code": "PHY.TST",
            "name": "Test chapter",
            "unit": "Mechanics",
            "subject": "Physics",
            "concepts": 1,
        }
    ]
    assert public(client, "/v1/catalogue/chapters/PHY.TST/concepts") == [
        {"code": CODE, "name": "Lever arm", "problems": 3}
    ]
    shown = public(client, PROBLEMS)
    assert shown[0] == {
        "code": FIRST,
        "type": "numeric",
        "difficulty": 2,
        "estimated_minutes": 3.0,
    }
    assert [problem["type"] for problem in shown] == ["numeric", "mcq_single", "mcq_multi"]
    assert drafts(approver) == []


def test_the_catalogue_gives_nothing_away(
    client: TestClient, author: Person, approver: Person
) -> None:
    import_content(author, PACK)
    approve_all(approver)

    pages = ("/v1/catalogue/chapters", "/v1/catalogue/chapters/PHY.TST/concepts", PROBLEMS)
    everything = "".join(client.get(page).text for page in pages)

    for secret in (
        *("answer", "solution", "hint", "misconception", "stem", "FULL_FORCE"),
        *("perpendicular", "2.5", "nudge", author.id, approver.id, "starter"),
    ):
        assert secret not in everything


def test_a_concept_must_be_approved_before_its_problems(author: Person, approver: Person) -> None:
    import_content(author, PACK)
    refused = decide(approver, "problems", find(approver, FIRST))
    assert refused.status_code == 409
    assert "Concept" in refused.json()["message"]


def test_nobody_approves_their_own_work(
    client: TestClient, author: Person, approver: Person, database: str
) -> None:
    import_content(author, PACK)
    with connect(database) as connection:
        connection.execute(
            "INSERT INTO staff_roles (account_id, role) VALUES (%s, 'approver')", (author.id,)
        )
    concept = find(author, CODE, "concepts")
    assert decide(author, "concepts", concept).status_code == 403

    # Anyone who changed the draft counts, not only the last person.
    assert edit(approver, "concepts", concept, name="Better name").status_code == 200
    changed = find(author, CODE, "concepts")
    assert decide(author, "concepts", changed).status_code == 403
    assert decide(approver, "concepts", changed).status_code == 403
    assert public(client, "/v1/catalogue/chapters") == []


def test_rejecting_needs_a_note_and_keeps_it_out(
    client: TestClient, author: Person, approver: Person
) -> None:
    import_content(author, PACK)
    decide(approver, "concepts", find(approver, CODE, "concepts"))
    problem = find(approver, FIRST)

    assert decide(approver, "problems", problem, "reject").status_code == 422
    assert decide(approver, "problems", problem, "reject", note=" ").status_code == 422
    assert decide(approver, "problems", problem, "reject", note="Wrong unit").status_code == 204

    assert public(client, PROBLEMS) == []
    rejected = read(approver, "problems", problem["id"])
    assert rejected["status"] == "rejected"
    assert rejected["reviews"][0]["note"] == "Wrong unit"
    # It's decided. Changing it takes a new version.
    assert decide(approver, "problems", rejected).status_code == 409


def test_every_decision_records_who_when_and_which_version(
    author: Person, approver: Person, database: str
) -> None:
    import_content(author, PACK)
    concept = find(approver, CODE, "concepts")
    decide(approver, "concepts", concept)

    [review] = read(approver, "concepts", concept["id"])["reviews"]
    assert review.pop("created_at")
    assert review == {"decision": "approved", "reviewed_by": approver.id, "note": ""}
    records = query(database, "SELECT kind, version_id::text, code, version FROM content_reviews")
    assert records == [("concepts", concept["id"], CODE, 1)]


def test_only_what_was_seen_can_be_approved(author: Person, approver: Person) -> None:
    """If an author uploads a change while someone is reading, they must look again."""
    import_content(author, PACK)
    seen = find(approver, CODE, "concepts")
    import_content(author, PACK | {CONCEPT_FILE: CONCEPT.replace("Lever arm", "Changed")})

    assert decide(approver, "concepts", seen).status_code == 409
    assert decide(approver, "concepts", seen, "reject", note="x").status_code == 409
    assert decide(approver, "concepts", find(approver, CODE, "concepts")).status_code == 204


def test_two_approvers_at_once_record_one_decision(
    author: Person, approver: Person, database: str
) -> None:
    import_content(author, PACK)
    concept = find(approver, CODE, "concepts")
    with ThreadPoolExecutor(3) as pool:
        codes = pool.map(lambda _: decide(approver, "concepts", concept).status_code, range(3))
    assert sorted(codes) == [204, 409, 409]
    assert query(database, "SELECT count(*) FROM content_reviews") == [(1,)]


def test_likely_mistakes_must_match_the_approved_concept(author: Person, approver: Person) -> None:
    import_content(author, PACK)
    approve_all(approver)

    renamed = CONCEPT.replace("FULL_FORCE", "WHOLE_FORCE")
    import_content(author, {CONCEPT_FILE: renamed})
    refused = decide(approver, "concepts", find(approver, CODE, "concepts"))
    assert refused.status_code == 409
    assert "FULL_FORCE" in refused.json()["message"]

    # And the other way: a Problem that uses a mistake the approved Concept doesn't list yet
    problem = NUMERIC.replace("FULL_FORCE", "WHOLE_FORCE").replace("version: 1", "version: 2")
    import_content(author, {NUMERIC_FILE: problem})
    refused = decide(approver, "problems", find(approver, FIRST))
    assert refused.status_code == 409
    assert "WHOLE_FORCE" in refused.json()["message"]


def test_a_problem_with_a_picture_waits_until_pictures_work(
    author: Person, approver: Person
) -> None:
    picture = "images:\n  - {file: a.svg, alt: A lever, placement: stem}\nanswer:\n"
    import_content(author, PACK | {NUMERIC_FILE: NUMERIC.replace("answer:\n", picture, 1)})
    decide(approver, "concepts", find(approver, CODE, "concepts"))
    refused = decide(approver, "problems", find(approver, FIRST))
    assert refused.status_code == 409
    assert "picture" in refused.json()["message"]


# Editing


def test_editing_approved_content_makes_a_draft_and_leaves_it_live(
    client: TestClient, author: Person, approver: Person, person: SignIn, database: str
) -> None:
    import_content(author, PACK)
    problem = find(approver, FIRST)
    approve_all(approver)
    live = read(approver, "problems", problem["id"])

    draft = edit(author, "problems", live, difficulty=5).json()

    assert (draft["version"], draft["status"]) == (2, "draft")
    assert draft["id"] != live["id"]
    assert public(client, PROBLEMS)[0]["difficulty"] == 2
    assert read(approver, "problems", live["id"])["content"]["difficulty"] == 2
    # A second edit must start from the draft, so that it isn't lost.
    assert edit(author, "problems", live, difficulty=4).status_code == 409

    assert decide(approver, "problems", draft).status_code == 204
    assert public(client, PROBLEMS)[0]["difficulty"] == 5
    statuses = query(
        database,
        "SELECT version, v.status FROM problem_versions v JOIN problems p ON p.id = v.problem_id"
        " WHERE code LIKE '%0001' ORDER BY version",
    )
    assert statuses == [(1, "approved"), (2, "approved")]  # past Attempts keep theirs


def test_a_rejected_change_leaves_the_approved_version_live(
    client: TestClient, author: Person, approver: Person
) -> None:
    import_content(author, PACK)
    problem = find(approver, FIRST)
    approve_all(approver)
    live = read(approver, "problems", problem["id"])
    draft = edit(author, "problems", live, difficulty=5).json()
    decide(approver, "problems", draft, "reject", note="Too hard")
    assert public(client, PROBLEMS)[0]["difficulty"] == 2


def test_editing_a_draft_changes_it_in_place(author: Person, approver: Person) -> None:
    import_content(author, PACK)
    problem = find(author, FIRST)

    changed = edit(author, "problems", problem, difficulty=4).json()

    assert (changed["id"], changed["version"]) == (problem["id"], 1)
    assert changed["content"]["difficulty"] == 4
    assert edit(author, "problems", problem, difficulty=3).status_code == 409  # an older copy


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"difficulty": 9}, "difficulty: This should be 5 or less"),
        ({"stem": "Open $x"}, "stem: A $ is missing"),
        ({"id": "PHY-TST-TORQUE_LEVER-0009"}, "code can't change"),
        ({"concept": "PHY.TST.OTHER"}, "concept: This doesn't match"),
        ({"type": "essay"}, "type: This should be one of"),
    ],
)
def test_edits_get_the_same_checks_as_uploads(
    author: Person, changes: dict[str, Any], words: str
) -> None:
    import_content(author, PACK)
    refused = edit(author, "problems", find(author, FIRST), **changes)
    assert refused.status_code == 422
    assert words in refused.json()["message"]


def test_uploading_the_same_file_after_an_edit_is_unchanged(author: Person) -> None:
    import_content(author, PACK)
    concept = find(author, CODE, "concepts")
    edit(author, "concepts", concept, name="Other")
    edit(author, "concepts", find(author, CODE, "concepts"), name="Lever arm")
    assert import_content(author, PACK)["concepts"]["unchanged"] == 1


# The live Content Set


@pytest.fixture
def two_sets(author: Person, approver: Person) -> None:
    import_content(author, PACK)
    approve_all(approver)
    better = {
        CONCEPT_FILE: CONCEPT.replace("Lever arm", "Better name"),
        NUMERIC_FILE: NUMERIC.replace("difficulty: 2", "difficulty: 5"),
    }
    import_content(author, better, content_set="regenerated-v1")


def switch(staff: Person, name: str) -> Response:
    return staff.call("PUT", LIVE, json={"content_set": name})


def shown(client: TestClient) -> tuple[str, int]:
    [concept] = public(client, "/v1/catalogue/chapters/PHY.TST/concepts")
    assert concept["problems"] == len(public(client, PROBLEMS))
    return concept["name"], concept["problems"]


@pytest.mark.usefixtures("two_sets")
def test_switching_sets_and_back(client: TestClient, approver: Person) -> None:
    assert switch(approver, "regenerated-v1").status_code == 409  # nothing approved there yet
    approve_all(approver)
    assert shown(client) == ("Lever arm", 3)  # approving doesn't replace the live set

    assert switch(approver, "regenerated-v1").status_code == 204
    assert shown(client) == ("Better name", 1)
    assert switch(approver, "starter").status_code == 204
    assert switch(approver, "starter").status_code == 204  # safe to repeat
    assert shown(client) == ("Lever arm", 3)

    live = approver.call("GET", LIVE).json()
    assert live["live"] == "starter"
    assert live["sets"] == [
        {"content_set": "regenerated-v1", "approved_problems": 1},
        {"content_set": "starter", "approved_problems": 3},
    ]
    changes = live["changes"]
    assert [(each["from_set"], each["to_set"]) for each in changes] == [
        ("regenerated-v1", "starter"),
        ("starter", "regenerated-v1"),
        (None, "starter"),
    ]
    assert {each["changed_by"] for each in changes} == {approver.id}
    assert all(each["created_at"] for each in changes)


def test_unknown_concepts_and_sets(client: TestClient, author: Person, approver: Person) -> None:
    import_content(author, PACK)
    assert switch(approver, "nothing").status_code == 409
    other = "/v1/staff/concepts/PHY.NO.SUCH/live-set"
    assert approver.call("GET", other).status_code == 404
    assert approver.call("PUT", other, json={"content_set": "starter"}).status_code == 404
    assert client.get("/v1/catalogue/chapters/PHY.NO/concepts").status_code == 404
    assert client.get(PROBLEMS).status_code == 404  # a draft looks the same as nothing
    unknown = {"id": str(uuid.uuid4()), "updated_at": "2026-01-01T00:00:00Z", "content": {}}
    assert decide(approver, "problems", unknown).status_code == 404
    assert edit(approver, "concepts", unknown).status_code == 404
    assert approver.call("GET", f"{STAFF}/concepts/{unknown['id']}").status_code == 404


# Who may do what


def test_authors_can_read_and_edit_but_not_decide(author: Person) -> None:
    import_content(author, PACK)
    concept = find(author, CODE, "concepts")
    assert decide(author, "concepts", concept).status_code == 403
    assert decide(author, "concepts", concept, "reject", note="x").status_code == 403
    assert switch(author, "starter").status_code == 403


# Lists


def test_the_review_queue_comes_in_pages_and_can_be_narrowed(author: Person) -> None:
    import_content(author, PACK)
    import_content(author, PACK, content_set="other")

    seen: list[str] = []
    after: dict[str, str] = {}
    for _ in range(3):
        params = {"limit": "2", "content_set": "starter", "concept": CODE} | after
        page = author.call("GET", f"{STAFF}/problems", params=params).json()
        seen += [item["code"] for item in page["items"]]
        if page["next"] is None:
            break
        after = {"after": page["next"]}
    assert sorted(seen) == [FIRST, FIRST.replace("1", "2"), FIRST.replace("1", "3")]
    assert len(drafts(author)) == 6
    assert drafts(author, status="approved") == []
    assert drafts(author, concept="PHY.TST.OTHER") == []
    assert "content" not in drafts(author)[0]  # ask for one to see it in full


def test_the_catalogue_comes_in_pages(client: TestClient, author: Person, approver: Person) -> None:
    import_content(author, PACK)
    approve_all(approver)

    first = client.get(PROBLEMS, params={"limit": 2}).json()
    assert [item["code"][-1] for item in first["items"]] == ["1", "2"]
    second = client.get(PROBLEMS, params={"limit": 2, "after": first["next"]}).json()
    assert ([item["code"][-1] for item in second["items"]], second["next"]) == (["3"], None)
    assert client.get(PROBLEMS, params={"limit": 101}).status_code == 422


# The cache


def test_the_catalogue_is_cached_until_something_is_approved(
    client: TestClient, author: Person, approver: Person
) -> None:
    import_content(author, PACK)
    approve_all(approver)
    pages = ("/v1/catalogue/chapters", "/v1/catalogue/chapters/PHY.TST/concepts", PROBLEMS)
    for page in pages:
        public(client, page)

    with expect_queries(0):
        for page in pages:
            public(client, page)
            public(client, page, limit=1)

    draft = edit(author, "problems", _live(approver), difficulty=5).json()
    decide(approver, "problems", draft)
    assert public(client, PROBLEMS)[0]["difficulty"] == 5


def _live(staff: Person) -> dict[str, Any]:
    [found] = [each for each in drafts(staff, status="approved") if each["code"] == FIRST]
    return read(staff, "problems", found["id"])


def test_the_catalogue_works_without_redis(
    author: Person,
    approver: Person,
    start_app: Callable[..., TestClient],
    database: str,
    closed_port: int,
) -> None:
    import_content(author, PACK)
    approve_all(approver)
    without = start_app(database_url=database, redis_url=f"redis://127.0.0.1:{closed_port}/0")
    assert len(public(without, PROBLEMS)) == 3
