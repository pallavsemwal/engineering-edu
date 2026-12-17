import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.core.config import settings
from tests.conftest import StartApp
from tests.google import CLIENT_ID, FakeGoogle, fake_google


@pytest.fixture(scope="module")
def google() -> Iterator[FakeGoogle]:
    with fake_google() as google:
        yield google


@pytest.fixture
def client(
    start_app: StartApp, database: str, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    monkeypatch.setattr(settings, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "google_keys_url", google.keys_url)
    return start_app(database_url=database)


def sign_in(client: TestClient, token: str) -> Response:
    response: Response = client.post("/v1/auth/google", json={"id_token": token})
    return response


def as_student(client: TestClient, google: FakeGoogle, **claims: Any) -> dict[str, str]:
    """Sign in and return the headers that prove it."""
    response = sign_in(client, google.token(**claims))
    assert response.status_code == 200, response.text
    return {"authorization": f"Bearer {response.json()['session_token']}"}


def birthday(age: int, *, days: int = 0) -> str:
    """The date of birth of someone who turned `age` today in India, or `days` later."""
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=days)
    try:
        return day.replace(year=day.year - age).isoformat()
    except ValueError:  # 29 February in a year without one
        return date(day.year - age, 3, 1).isoformat()


# Signing in


def test_a_new_student_signs_in_and_sees_their_profile(
    client: TestClient, google: FakeGoogle
) -> None:
    headers = as_student(client, google, name="Asha Verma", email="asha@example.com")

    profile = client.get("/v1/me", headers=headers)

    assert profile.status_code == 200
    assert profile.json() == {
        "id": profile.json()["id"],
        "name": "Asha Verma",
        "email": "asha@example.com",
        "date_of_birth": None,
        "next_step": "give_date_of_birth",
    }


def test_signing_in_again_returns_the_same_account_with_new_details(
    client: TestClient, google: FakeGoogle
) -> None:
    person = uuid.uuid4().hex
    first = client.get("/v1/me", headers=as_student(client, google, sub=person)).json()

    again = as_student(client, google, sub=person, email="new@example.com")

    second = client.get("/v1/me", headers=again).json()
    assert second["id"] == first["id"]
    assert second["email"] == "new@example.com"


def test_first_sign_ins_at_the_same_moment_make_one_account(
    client: TestClient, google: FakeGoogle
) -> None:
    person = uuid.uuid4().hex
    with ThreadPoolExecutor(8) as pool:
        headers = list(pool.map(lambda _: as_student(client, google, sub=person), range(8)))

    assert len({client.get("/v1/me", headers=h).json()["id"] for h in headers}) == 1


def test_people_who_share_an_email_address_get_separate_accounts(
    client: TestClient, google: FakeGoogle
) -> None:
    """Google's ID identifies a person. An address can be reused by someone else later."""
    one = client.get("/v1/me", headers=as_student(client, google)).json()
    two = client.get("/v1/me", headers=as_student(client, google)).json()

    assert one["email"] == two["email"]
    assert one["id"] != two["id"]


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param({"exp": int(time.time()) - 3600}, id="expired"),
        pytest.param({"aud": "another-app.apps.googleusercontent.com"}, id="for another app"),
        pytest.param({"iss": "https://evil.example.com"}, id="not from Google"),
        pytest.param({"email_verified": False}, id="email not verified"),
    ],
)
def test_rejects_a_token_that_is(
    client: TestClient, google: FakeGoogle, claims: dict[str, Any]
) -> None:
    response = sign_in(client, google.token(**claims))

    assert response.status_code == 401
    assert response.json()["message"] == "Google sign-in failed. Please try again."


def test_rejects_a_token_signed_by_someone_else(client: TestClient, google: FakeGoogle) -> None:
    assert sign_in(client, google.token(signed_by=FakeGoogle())).status_code == 401


def test_rejects_something_that_is_not_a_token(client: TestClient) -> None:
    assert sign_in(client, "not-a-token").status_code == 401


def test_says_so_when_google_cannot_be_reached(
    client: TestClient, google: FakeGoogle, closed_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "google_keys_url", f"http://127.0.0.1:{closed_port}/certs")

    response = sign_in(client, google.token())

    assert response.status_code == 503
    assert response.json()["code"] == "service_unavailable"


def test_sign_in_is_limited_for_each_address(
    client: TestClient, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "sign_in_attempts_per_minute", 3)

    statuses = [sign_in(client, "not-a-token").status_code for _ in range(3)]
    blocked = sign_in(client, google.token())

    assert statuses == [401, 401, 401]
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 60


# Sessions


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="nothing"),
        pytest.param({"authorization": "Bearer made-up"}, id="a made-up session"),
        pytest.param({"authorization": "Basic YTpi"}, id="another kind of sign-in"),
    ],
)
def test_profile_needs_a_real_session_not(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/v1/me", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_signing_out_ends_only_that_session(client: TestClient, google: FakeGoogle) -> None:
    person = uuid.uuid4().hex
    phone = as_student(client, google, sub=person)
    laptop = as_student(client, google, sub=person)

    assert client.post("/v1/auth/sign-out", headers=phone).status_code == 204

    assert client.get("/v1/me", headers=phone).status_code == 401
    assert client.get("/v1/me", headers=laptop).status_code == 200


def test_sessions_expire(
    client: TestClient, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "session_days", 0)

    assert client.get("/v1/me", headers=as_student(client, google)).status_code == 401


# Date of birth


def give_date_of_birth(client: TestClient, headers: dict[str, str], value: str) -> Response:
    response: Response = client.put(
        "/v1/me/date-of-birth", headers=headers, json={"date_of_birth": value}
    )
    return response


@pytest.mark.parametrize(
    ("date_of_birth", "next_step"),
    [
        pytest.param(birthday(18), None, id="18 today"),
        pytest.param(birthday(18, days=1), "get_guardian_consent", id="18 tomorrow"),
        pytest.param(birthday(16), "get_guardian_consent", id="16"),
        pytest.param(birthday(40), None, id="40"),
    ],
)
def test_date_of_birth_decides_whether_a_guardian_is_needed(
    client: TestClient, google: FakeGoogle, date_of_birth: str, next_step: str | None
) -> None:
    headers = as_student(client, google)

    response = give_date_of_birth(client, headers, date_of_birth)

    assert response.status_code == 200
    profile = client.get("/v1/me", headers=headers).json()
    assert profile == response.json()
    assert profile["date_of_birth"] == date_of_birth
    assert profile["next_step"] == next_step


def test_date_of_birth_cannot_be_changed_later(client: TestClient, google: FakeGoogle) -> None:
    """Otherwise a student under 18 could claim to be an adult and skip their guardian."""
    headers = as_student(client, google)
    give_date_of_birth(client, headers, birthday(16))

    response = give_date_of_birth(client, headers, birthday(20))

    assert response.status_code == 409
    assert client.get("/v1/me", headers=headers).json()["date_of_birth"] == birthday(16)


@pytest.mark.parametrize("value", ["2999-01-01", "1850-01-01", "yesterday"])
def test_rejects_an_impossible_date_of_birth(
    client: TestClient, google: FakeGoogle, value: str
) -> None:
    headers = as_student(client, google)

    response = give_date_of_birth(client, headers, value)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert client.get("/v1/me", headers=headers).json()["date_of_birth"] is None


def test_one_student_cannot_see_or_change_another(client: TestClient, google: FakeGoogle) -> None:
    asha = as_student(client, google, name="Asha")
    ravi = as_student(client, google, name="Ravi")

    give_date_of_birth(client, asha, birthday(16))

    assert client.get("/v1/me", headers=ravi).json()["name"] == "Ravi"
    assert client.get("/v1/me", headers=ravi).json()["date_of_birth"] is None
