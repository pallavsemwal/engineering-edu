from collections.abc import Iterator

import pytest
from pydantic import SecretStr

from app.commands.make_admin import main as make_admin
from app.core.config import ModelSettings, settings
from tests.ai_providers import KEY, FakeProvider, fake_provider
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


@pytest.fixture
def ai(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeProvider]:
    """A stand-in AI for the tutor. Speaks OpenAI's format unless the test asks for another."""
    with fake_provider(getattr(request, "param", "openai")) as provider:
        monkeypatch.setattr(settings, "gemini_api_key", SecretStr(KEY))
        monkeypatch.setattr(settings, "llm_retry_seconds", 0.01)
        model = ModelSettings(provider=provider.name, model="small", base_url=provider.base_url)
        monkeypatch.setattr(settings, "llm_tutor", model)
        yield provider


@pytest.fixture
def chooser(ai: FakeProvider, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeProvider]:
    """A second stand-in AI, which only decides what the tutor does next.

    Without it, that job has no model, and the tutor falls back to asking a question.
    """
    with fake_provider("openai") as provider:
        model = ModelSettings(provider="openai", model="tiny", base_url=provider.base_url)
        monkeypatch.setattr(settings, "llm_tutor_decide", model)
        yield provider
