from collections.abc import Iterator

import pytest

from app.commands.make_admin import main as make_admin
from tests.databases import migrated_database
from tests.people import Person, SignIn


@pytest.fixture
def database() -> Iterator[str]:
    """A database for each test, because content is shared by everyone."""
    with migrated_database() as url:
        yield url


@pytest.fixture
def author(person: SignIn) -> Person:
    admin, author = person("Meera"), person("Ravi")
    assert make_admin([admin.id]) == 0
    assert admin.call("PUT", f"/v1/staff/{author.id}/roles/author").status_code == 204
    return author
