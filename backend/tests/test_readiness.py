import time

from tests.conftest import StartApp


def test_ready_when_postgres_and_redis_answer(start_app: StartApp) -> None:
    response = start_app().get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}


def test_not_ready_and_names_postgres_when_postgres_is_down(
    start_app: StartApp, closed_port: int
) -> None:
    client = start_app(database_url=f"postgresql+psycopg://u:p@127.0.0.1:{closed_port}/x")

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"postgres": "failed", "redis": "ok"},
    }


def test_not_ready_and_names_redis_when_redis_is_down(
    start_app: StartApp, closed_port: int
) -> None:
    client = start_app(redis_url=f"redis://127.0.0.1:{closed_port}/0")

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"postgres": "ok", "redis": "failed"},
    }


def test_not_ready_soon_after_postgres_hangs(start_app: StartApp, silent_port: int) -> None:
    client = start_app(database_url=f"postgresql+psycopg://u:p@127.0.0.1:{silent_port}/x")

    started = time.monotonic()
    response = client.get("/health/ready")
    elapsed = time.monotonic() - started

    assert response.status_code == 503
    assert response.json()["checks"]["postgres"] == "failed"
    assert elapsed < 4  # the check gives up after 2 seconds; the rest is slack for slow machines


def test_still_alive_when_postgres_and_redis_are_down(
    start_app: StartApp, closed_port: int
) -> None:
    client = start_app(
        database_url=f"postgresql+psycopg://u:p@127.0.0.1:{closed_port}/x",
        redis_url=f"redis://127.0.0.1:{closed_port}/0",
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
