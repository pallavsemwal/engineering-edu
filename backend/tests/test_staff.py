import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.commands.make_admin import main as make_admin
from app.main import create_app
from tests.databases import migrated_database
from tests.google import FakeGoogle
from tests.query_count import expect_queries
from tests.signing_in import as_student


@pytest.fixture
def database() -> Iterator[str]:
    """A database for each test, because the rule about the last admin looks at all of them."""
    with migrated_database() as url:
        yield url


@dataclass
class Person:
    client: TestClient
    headers: dict[str, str]
    id: str
    email: str

    def call(self, method: str, path: str, **options: Any) -> Response:
        response: Response = self.client.request(method, path, headers=self.headers, **options)
        return response

    def give(self, person: "Person", role: str) -> Response:
        return self.call("PUT", f"/v1/staff/{person.id}/roles/{role}")

    def remove(self, person: "Person", role: str) -> Response:
        return self.call("DELETE", f"/v1/staff/{person.id}/roles/{role}")

    def roles(self) -> list[str] | None:
        """This person's roles, or None if staff endpoints refuse them."""
        response = self.call("GET", "/v1/staff/me")
        if response.status_code == 403:
            return None
        roles: list[str] = response.json()["roles"]
        return roles


@pytest.fixture
def person(client: TestClient, google: FakeGoogle) -> Any:
    def person(name: str, **claims: Any) -> Person:
        email = claims.pop("email", f"{name.lower()}@example.com")
        headers = as_student(client, google, name=name, email=email, **claims)
        account = client.get("/v1/me", headers=headers).json()
        return Person(client, headers, account["id"], email)

    return person


@pytest.fixture
def admin(person: Any) -> Person:
    admin: Person = person("Meera")
    assert make_admin([admin.email]) == 0
    return admin


# Who can get in

STAFF_ROUTES = [
    (method.upper(), path)
    for path, methods in create_app().openapi()["paths"].items()
    if path.startswith("/v1/staff")
    for method in methods
]


def test_there_are_staff_endpoints_to_check() -> None:
    assert len(STAFF_ROUTES) >= 6


@pytest.mark.parametrize(("method", "path"), STAFF_ROUTES)
def test_students_and_visitors_are_refused_on_every_staff_endpoint(
    client: TestClient, person: Any, method: str, path: str
) -> None:
    """Finds the endpoints itself, so a new staff endpoint is checked without changing this test."""
    student = person("Asha")
    path = path.replace("{account_id}", student.id).replace("{role}", "admin")

    assert client.request(method, path).status_code == 401
    assert student.call(method, path).status_code == 403
    assert student.roles() is None


def test_authors_and_approvers_cannot_manage_staff(admin: Person, person: Any) -> None:
    ravi = person("Ravi")
    admin.give(ravi, "author")
    admin.give(ravi, "approver")

    assert ravi.give(ravi, "admin").status_code == 403
    assert ravi.remove(admin, "admin").status_code == 403
    assert ravi.call("GET", "/v1/staff").status_code == 403
    assert ravi.call("GET", "/v1/staff/changes").status_code == 403
    assert ravi.call("POST", "/v1/staff/find", json={"email": admin.email}).status_code == 403
    assert ravi.roles() == ["approver", "author"]


# Giving and removing roles


def test_an_admin_finds_someone_by_email_and_gives_them_roles(admin: Person, person: Any) -> None:
    ravi = person("Ravi", email="Ravi@Example.com")

    found = admin.call("POST", "/v1/staff/find", json={"email": " ravi@example.com "}).json()
    assert [(item["id"], item["name"], item["roles"]) for item in found["items"]] == [
        (ravi.id, "Ravi", [])
    ]
    assert admin.give(ravi, "author").status_code == 204
    assert admin.give(ravi, "approver").status_code == 204

    assert ravi.roles() == ["approver", "author"]


def test_finding_someone_shows_everyone_who_shares_the_address(admin: Person, person: Any) -> None:
    """An address can pass to someone else, so the admin must see both and choose."""
    people = {person("Ravi", email="shared@example.com").id for _ in range(2)}

    found = admin.call("POST", "/v1/staff/find", json={"email": "shared@example.com"}).json()

    assert {item["id"] for item in found["items"]} == people


def test_a_removed_role_stops_working_at_once(admin: Person, person: Any) -> None:
    ravi = person("Ravi")
    admin.give(ravi, "author")
    admin.give(ravi, "approver")

    assert admin.remove(ravi, "approver").status_code == 204
    assert ravi.roles() == ["author"]

    admin.remove(ravi, "author")
    assert ravi.roles() is None


def test_rejects_an_unknown_person_or_role(admin: Person, person: Any) -> None:
    assert admin.call("PUT", f"/v1/staff/{uuid.uuid4()}/roles/author").status_code == 404
    assert admin.give(person("Ravi"), "superuser").status_code == 422


def test_there_is_always_at_least_one_admin(admin: Person, person: Any) -> None:
    assert admin.remove(admin, "admin").status_code == 409
    assert admin.roles() == ["admin"]

    ravi = person("Ravi")
    admin.give(ravi, "admin")
    assert admin.remove(admin, "admin").status_code == 204
    assert admin.roles() is None


def test_two_admins_cannot_remove_each_other_at_the_same_moment(admin: Person, person: Any) -> None:
    ravi = person("Ravi")
    for _ in range(5):
        admin.give(ravi, "admin")
        ravi.give(admin, "admin")
        with ThreadPoolExecutor(2) as pool:
            list(
                pool.map(
                    lambda pair: pair[0].remove(pair[1], "admin"), [(admin, ravi), (ravi, admin)]
                )
            )

        left = [one for one in (admin, ravi) if one.roles() == ["admin"]]
        assert len(left) == 1
        admin, ravi = left[0], ravi if left[0] is admin else admin


# The record of changes


def test_every_change_is_recorded_with_who_made_it(admin: Person, person: Any) -> None:
    ravi = person("Ravi")
    admin.give(ravi, "author")
    admin.give(ravi, "author")  # already has it, so nothing changed
    admin.remove(ravi, "author")
    admin.remove(ravi, "author")

    changes = admin.call("GET", "/v1/staff/changes").json()["items"]

    assert [(c["account_id"], c["role"], c["change"], c["changed_by"]) for c in changes] == [
        (ravi.id, "author", "removed", admin.id),
        (ravi.id, "author", "given", admin.id),
        (admin.id, "admin", "given", None),  # from the command line
    ]
    assert all(change["created_at"] for change in changes)


def test_changes_come_in_pages_newest_first(admin: Person, person: Any) -> None:
    ravi = person("Ravi")
    admin.give(ravi, "author")
    admin.give(ravi, "approver")

    first = admin.call("GET", "/v1/staff/changes", params={"limit": 2}).json()
    second = admin.call(
        "GET", "/v1/staff/changes", params={"limit": 2, "after": first["next"]}
    ).json()

    assert [change["role"] for change in first["items"]] == ["approver", "author"]
    assert [change["role"] for change in second["items"]] == ["admin"]
    assert second["next"] is None


# Listing staff


def test_lists_only_staff_in_pages(admin: Person, person: Any) -> None:
    ravi, sana = person("Ravi"), person("Sana")
    person("Asha")  # a student
    admin.give(ravi, "author")
    admin.give(ravi, "approver")
    admin.give(sana, "author")

    first = admin.call("GET", "/v1/staff", params={"limit": 2}).json()
    second = admin.call("GET", "/v1/staff", params={"limit": 2, "after": first["next"]}).json()

    assert len(first["items"]) == 2
    assert second["next"] is None
    assert {item["name"]: item["roles"] for item in first["items"] + second["items"]} == {
        "Meera": ["admin"],
        "Ravi": ["approver", "author"],
        "Sana": ["author"],
    }


def test_listing_more_staff_takes_no_more_queries(admin: Person, person: Any) -> None:
    for number in range(5):
        admin.give(person(f"Teacher{number}"), "author")

    with expect_queries(4):  # the session, the admin's roles, the staff, their roles
        assert len(admin.call("GET", "/v1/staff").json()["items"]) == 6


def test_refuses_an_unreasonable_page_size(admin: Person) -> None:
    assert admin.call("GET", "/v1/staff", params={"limit": 1000}).status_code == 422


# The first admin


def test_the_command_needs_someone_who_has_signed_in(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    assert make_admin(["nobody@example.com"]) == 1
    assert "sign in" in capsys.readouterr().out


def test_the_command_refuses_an_address_shared_by_two_accounts(
    person: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    one, two = person("Ravi", email="r@example.com"), person("Ravi", email="r@example.com")

    assert make_admin(["r@example.com"]) == 1
    output = capsys.readouterr().out
    assert one.id in output
    assert two.id in output
    assert make_admin([one.id]) == 0
    assert (one.roles(), two.roles()) == (["admin"], None)


def test_the_command_can_be_run_again(admin: Person) -> None:
    assert make_admin([admin.email]) == 0
    assert admin.roles() == ["admin"]
