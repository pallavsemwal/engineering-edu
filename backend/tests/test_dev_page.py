import pytest

from app.core.config import settings
from tests.conftest import StartApp


@pytest.mark.parametrize("page", ["sign-in", "consent"])
def test_the_try_it_pages_use_our_google_client_id(
    start_app: StartApp, monkeypatch: pytest.MonkeyPatch, page: str
) -> None:
    monkeypatch.setattr(settings, "google_client_id", "abc.apps.googleusercontent.com")

    response = start_app().get(f"/dev/{page}")

    assert response.status_code == 200
    assert 'data-client_id="abc.apps.googleusercontent.com"' in response.text


def test_the_try_it_page_does_not_exist_outside_local(
    start_app: StartApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "env", "production")

    assert start_app().get("/dev/sign-in").status_code == 404
