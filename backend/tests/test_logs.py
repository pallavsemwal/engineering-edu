"""Run the real server and read everything it prints, including the web server's own logs."""

import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import httpx

from app.core.config import settings

BACKEND = Path(__file__).resolve().parent.parent
EMAIL = "asha.verma@example.com"
TOKEN = "tok-7f3a9c"  # noqa: S105 - made up for this test


@contextmanager
def running_server(
    port: int, log_path: Path, environment: Mapping[str, str] | None = None
) -> Iterator[httpx.Client]:
    env = (
        os.environ
        | dict(environment or {})
        | {
            "PROVEIT_DATABASE_URL": settings.database_url,
            "PROVEIT_REDIS_URL": settings.redis_url,
        }
    )
    command = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)]
    with (
        log_path.open("w") as log,
        subprocess.Popen(command, cwd=BACKEND, env=env, stdout=log, stderr=log) as server,  # noqa: S603
        httpx.Client(base_url=f"http://127.0.0.1:{port}") as client,
    ):
        try:
            _wait_until_up(client)
            yield client
        finally:
            server.terminate()


def _wait_until_up(client: httpx.Client) -> None:
    deadline = time.monotonic() + 20
    while True:
        try:
            client.get("/health")
            return
        except httpx.TransportError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def test_personal_data_in_a_request_never_reaches_the_logs(
    closed_port: int, tmp_path: Path
) -> None:
    log_path = tmp_path / "server.log"
    with running_server(closed_port, log_path) as client:
        client.post(
            f"/health/{EMAIL}",
            params={"email": EMAIL, "token": TOKEN},
            json={"email": EMAIL, "token": TOKEN},
            headers={"authorization": f"Bearer {TOKEN}", "cookie": f"session={TOKEN}"},
        )
        ready = client.get("/health/ready", params={"email": EMAIL})

    logs = log_path.read_text()
    assert EMAIL not in logs
    assert EMAIL.replace("@", "%40") not in logs
    assert TOKEN not in logs
    # Guard against passing only because nothing was logged.
    requests = [line for line in logs.splitlines() if ready.headers["x-request-id"] in line]
    assert len(requests) == 1
    entry = json.loads(requests[0])
    assert entry["method"] == "GET"
    assert entry["route"] == "/health/ready"
    assert entry["status"] == 200
    assert entry["duration_ms"] >= 0


def test_unknown_addresses_are_logged_without_the_address(closed_port: int, tmp_path: Path) -> None:
    log_path = tmp_path / "server.log"
    with running_server(closed_port, log_path) as client:
        response = client.get(f"/reset/{TOKEN}")

    [line] = [
        line
        for line in log_path.read_text().splitlines()
        if response.headers["x-request-id"] in line
    ]
    assert json.loads(line)["route"] == "unknown"
    assert json.loads(line)["status"] == 404
