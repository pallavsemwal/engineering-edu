"""Free and Premium: which Concepts a student can use, and who decides."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from httpx import Response

from app.main import create_app
from tests.consenting import notice_version
from tests.content.pack import CONCEPT, CONCEPT_FILE, PACK, import_content, query
from tests.content.test_approval import CODE, approve_all, public
from tests.databases import connect
from tests.people import Person, SignIn
from tests.query_count import expect_queries

INDIA = ZoneInfo("Asia/Kolkata")
CONCEPTS = "/v1/catalogue/chapters/PHY.TST/concepts"
FREE = f"/v1/staff/concepts/{CODE}/free"
PLAN = "/v1/student/plan"


def today() -> date:
    return datetime.now(INDIA).date()


def premium(student: Person) -> str:
    return f"/v1/staff/students/{student.id}/premium"


def grant(admin: Person, student: Person, ends_on: date) -> Response:
    return admin.call("PUT", premium(student), json={"ends_on": ends_on.isoformat()})


def set_free(staff: Person, free: bool, concept: str = CODE) -> Response:
    return staff.call("PUT", f"/v1/staff/concepts/{concept}/free", json={"free": free})


@pytest.fixture
def student(person: SignIn) -> Person:
    """An adult who has agreed for themselves."""
    student = person("Asha", age=20)
    body = {"notice_version": notice_version(student)}
    assert student.call("POST", "/v1/consent", json=body).status_code == 204
    return student


@pytest.fixture
def live_concept(author: Person, approver: Person) -> None:
    import_content(author, PACK)
    approve_all(approver)


def use(student: Person, concept: str = CODE) -> Response:
    """Use a Concept through the shared check that every learning endpoint will take."""
    from app.api.plan_access import get_usable_concept

    def learn(code: Annotated[str, Depends(get_usable_concept)]) -> str:
        return code

    app: Any = student.client.app
    if not any(getattr(route, "name", "") == "learn" for route in app.routes):
        app.add_api_route("/v1/student/test/{concept}", learn, name="learn")
    return student.call("GET", f"/v1/student/test/{concept}")


# What a student can use


@pytest.mark.usefixtures("live_concept")
def test_every_student_starts_on_free(student: Person) -> None:
    assert student.call("GET", PLAN).json() == {"plan": "free", "premium_until": None}


@pytest.mark.usefixtures("live_concept")
def test_a_free_student_can_use_only_free_concepts(student: Person, approver: Person) -> None:
    refused = use(student)
    assert refused.status_code == 402
    assert refused.json()["code"] == "payment_required"
    assert refused.json()["message"] == "This Concept needs Premium."

    assert set_free(approver, True).status_code == 204
    assert use(student).json() == CODE

    assert set_free(approver, False).status_code == 204
    assert use(student).status_code == 402


@pytest.mark.usefixtures("live_concept")
def test_premium_opens_every_concept(student: Person, admin: Person) -> None:
    assert grant(admin, student, today() + timedelta(days=30)).status_code == 204
    assert use(student).json() == CODE


def test_premium_does_not_open_what_students_cannot_see(
    author: Person, admin: Person, student: Person
) -> None:
    """Drafts and unknown Concepts look the same, so nobody learns what is being written."""
    import_content(author, PACK)
    grant(admin, student, today() + timedelta(days=30))

    draft, unknown = use(student), use(student, "PHY.TST.NOTHING")

    assert (draft.status_code, unknown.status_code) == (404, 404)
    assert draft.json()["message"] == unknown.json()["message"]


@pytest.mark.usefixtures("live_concept")
def test_premium_is_for_one_student_only(student: Person, admin: Person, person: SignIn) -> None:
    other = person("Kabir", age=20)
    body = {"notice_version": notice_version(other)}
    other.call("POST", "/v1/consent", json=body)
    grant(admin, other, today() + timedelta(days=30))

    assert use(other).status_code == 200
    assert use(student).status_code == 402


@pytest.mark.usefixtures("live_concept")
def test_premium_does_not_replace_consent(admin: Person, person: SignIn) -> None:
    student = person("Asha", age=16)
    grant(admin, student, today() + timedelta(days=30))

    assert use(student).status_code == 403


@pytest.mark.usefixtures("live_concept")
def test_checking_access_takes_few_queries(student: Person, admin: Person) -> None:
    """It runs on every learning request: sign-in, consent, then one for the plan and Concept."""
    grant(admin, student, today() + timedelta(days=30))
    use(student)
    with expect_queries(baseline(student) + 1):
        assert use(student).status_code == 200


def baseline(student: Person) -> int:
    """How many queries sign-in and consent take on their own."""
    from app.api.student_access import ActiveStudent

    def nothing(student: ActiveStudent) -> None: ...

    app: Any = student.client.app
    app.add_api_route("/v1/student/nothing", nothing)
    for expected in range(10):
        try:
            with expect_queries(expected):
                student.call("GET", "/v1/student/nothing")
        except AssertionError:
            continue
        return expected
    raise AssertionError("more than 9 queries")


# The catalogue


@pytest.mark.usefixtures("live_concept")
def test_locked_concepts_stay_in_the_catalogue(client: TestClient, approver: Person) -> None:
    [locked] = public(client, CONCEPTS)
    assert (locked["code"], locked["free"]) == (CODE, False)

    set_free(approver, True)

    [free] = public(client, CONCEPTS)  # at once, although the catalogue is cached
    assert free["free"] is True


# Choosing the free Concepts


@pytest.mark.usefixtures("live_concept")
def test_every_choice_of_free_concept_is_recorded(approver: Person) -> None:
    assert set_free(approver, True).status_code == 204
    assert set_free(approver, True).status_code == 204  # no change, so nothing to record
    assert set_free(approver, False).status_code == 204

    setting = approver.call("GET", FREE).json()
    assert setting["free"] is False
    assert [each["free"] for each in setting["changes"]] == [False, True]
    assert {each["changed_by"] for each in setting["changes"]} == {approver.id}
    assert all(each["created_at"] for each in setting["changes"])


@pytest.mark.usefixtures("live_concept")
def test_free_stays_with_the_concept_when_its_content_is_replaced(
    client: TestClient, author: Person, approver: Person
) -> None:
    """Which Concepts are free is about the Concept, not about one Content Set (ADR-0007)."""
    set_free(approver, True)
    renamed = {CONCEPT_FILE: CONCEPT.replace("Lever arm", "Better name")}
    import_content(author, renamed, content_set="regenerated-v1")
    approve_all(approver)

    body = {"content_set": "regenerated-v1"}
    live_set = f"/v1/staff/concepts/{CODE}/live-set"
    assert approver.call("PUT", live_set, json=body).status_code == 204

    [concept] = public(client, CONCEPTS)
    assert (concept["name"], concept["free"]) == ("Better name", True)


@pytest.mark.usefixtures("live_concept")
def test_only_approvers_choose_the_free_concepts(author: Person, admin: Person) -> None:
    assert set_free(author, True).status_code == 403
    assert set_free(admin, True).status_code == 403


def test_an_unknown_concept_cannot_be_free(approver: Person) -> None:
    changed = set_free(approver, True, "PHY.TST.NOTHING")
    read = approver.call("GET", "/v1/staff/concepts/PHY.TST.NOTHING/free")
    for answer in (changed, read):
        assert (answer.status_code, answer.json()["message"]) == (404, "Concept not found.")


# Granting and ending Premium


def test_premium_lasts_to_the_end_of_its_last_day_in_india(student: Person, admin: Person) -> None:
    assert grant(admin, student, today()).status_code == 204

    plan = student.call("GET", PLAN).json()

    assert plan["plan"] == "premium"
    midnight = datetime.combine(today() + timedelta(days=1), datetime.min.time(), INDIA)
    assert datetime.fromisoformat(plan["premium_until"]) == midnight


@pytest.mark.usefixtures("live_concept")
def test_premium_ends_by_itself(student: Person, admin: Person, database: str) -> None:
    """Nothing has to run for it to end. The time is checked on each request."""
    grant(admin, student, today())
    assert use(student).status_code == 200

    with connect(database) as connection:
        connection.execute("UPDATE premium_access SET ends_at = now()")

    assert use(student).status_code == 402
    assert student.call("GET", PLAN).json() == {"plan": "free", "premium_until": None}


@pytest.mark.usefixtures("live_concept")
def test_an_admin_can_end_premium_early(student: Person, admin: Person) -> None:
    grant(admin, student, today() + timedelta(days=30))

    assert admin.call("DELETE", premium(student)).status_code == 204
    assert admin.call("DELETE", premium(student)).status_code == 204  # safe to repeat

    assert use(student).status_code == 402


def test_every_change_to_premium_is_recorded(student: Person, admin: Person) -> None:
    first, second = today() + timedelta(days=30), today() + timedelta(days=60)
    grant(admin, student, first)
    grant(admin, student, first)  # no change, so nothing to record
    grant(admin, student, second)
    admin.call("DELETE", premium(student))

    shown = admin.call("GET", premium(student)).json()

    assert shown["plan"] == "free"
    changes = shown["changes"]
    assert [(each["change"], each["ends_on"]) for each in changes] == [
        ("ended", None),
        ("granted", second.isoformat()),
        ("granted", first.isoformat()),
    ]
    assert {each["changed_by"] for each in changes} == {admin.id}
    assert all(each["created_at"] for each in changes)


def test_granting_twice_at_once_records_one_change(student: Person, admin: Person) -> None:
    ends_on = today() + timedelta(days=30)
    with ThreadPoolExecutor() as pool:
        answers = list(pool.map(lambda _: grant(admin, student, ends_on).status_code, range(4)))

    assert answers == [204] * 4
    assert len(admin.call("GET", premium(student)).json()["changes"]) == 1


def test_premium_cannot_end_in_the_past(student: Person, admin: Person) -> None:
    assert grant(admin, student, today() - timedelta(days=1)).status_code == 422
    assert student.call("GET", PLAN).json()["plan"] == "free"


def test_only_admins_grant_premium(
    student: Person, author: Person, approver: Person, admin: Person
) -> None:
    for staff in (author, approver):
        assert grant(staff, student, today()).status_code == 403
        assert staff.call("GET", premium(student)).status_code == 403
        assert staff.call("DELETE", premium(student)).status_code == 403


def test_premium_needs_an_account_that_is_staying(admin: Person, student: Person) -> None:
    assert student.call("DELETE", "/v1/me").status_code == 204
    body = {"ends_on": today().isoformat()}
    nobody = f"/v1/staff/students/{uuid.UUID(int=0)}/premium"

    for answer in (
        grant(admin, student, today()),
        admin.call("GET", nobody),
        admin.call("PUT", nobody, json=body),
        admin.call("DELETE", nobody),
    ):
        assert (answer.status_code, answer.json()["message"]) == (404, "Account not found.")


def test_the_record_outlives_the_account_without_naming_anyone(
    student: Person, admin: Person, database: str
) -> None:
    grant(admin, student, today() + timedelta(days=30))

    with connect(database) as connection:
        connection.execute("DELETE FROM accounts WHERE id = %s", (student.id,))

    assert query(database, "SELECT 1 FROM premium_access") == []
    [(account_id,)] = query(database, "SELECT account_id::text FROM premium_changes")
    assert account_id == student.id


def test_the_api_says_a_concept_can_need_premium() -> None:
    """Screen developers read this instead of guessing."""
    schema = create_app().openapi()["components"]["schemas"]
    assert "free" in schema["ConceptSummary"]["required"]
    assert schema["PlanResponse"]["properties"]["plan"]["enum"] == ["free", "premium"]
