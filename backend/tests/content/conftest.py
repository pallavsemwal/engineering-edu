from collections.abc import Iterator

import pytest

from app.commands.make_admin import main as make_admin
from tests.consenting import notice_version
from tests.content.pack import PACK, import_content
from tests.content.test_approval import CODE, approve_all
from tests.databases import connect, migrated_database
from tests.people import Person, SignIn


@pytest.fixture
def database() -> Iterator[str]:
    """A database for each test, because content is shared by everyone."""
    with migrated_database() as url:
        yield url


@pytest.fixture
def admin(person: SignIn) -> Person:
    admin = person("Meera")
    assert make_admin([admin.id]) == 0
    return admin


@pytest.fixture
def author(admin: Person, person: SignIn) -> Person:
    author = person("Ravi")
    assert admin.call("PUT", f"/v1/staff/{author.id}/roles/author").status_code == 204
    return author


@pytest.fixture
def approver(person: SignIn, database: str) -> Person:
    approver = person("Meera Approver")
    with connect(database) as connection:
        connection.execute(
            "INSERT INTO staff_roles (account_id, role) VALUES (%s, 'approver')", (approver.id,)
        )
    return approver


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


@pytest.fixture
def free_concept(live_concept: None, approver: Person) -> None:
    path = f"/v1/staff/concepts/{CODE}/free"
    assert approver.call("PUT", path, json={"free": True}).status_code == 204


@pytest.fixture
def other_student(person: SignIn) -> Person:
    other = person("Kabir", age=20)
    body = {"notice_version": notice_version(other)}
    assert other.call("POST", "/v1/consent", json=body).status_code == 204
    return other
