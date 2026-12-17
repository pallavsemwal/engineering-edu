"""Jobs go through the real Redis queue. Each test uses its own queue, away from any live worker."""

import asyncio
import json
import uuid
from typing import Any

import pytest
from arq import create_pool
from arq.connections import RedisSettings
from arq.worker import Function

from app.core.config import settings
from app.core.logs import configure_logs
from app.jobs.example import ping
from app.jobs.runner import create_worker, job

EMAIL = "asha@example.com"


def run_job(function: Function, *args: Any) -> Any:
    """Queue one job, run a worker until the queue is empty, and return the job's result."""

    async def run() -> Any:
        queue = f"test:{uuid.uuid4().hex}"
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        worker = create_worker([function], queue_name=queue, burst=True)
        try:
            queued = await pool.enqueue_job(function.name, *args, _queue_name=queue)
            assert queued is not None
            await worker.async_run()
            return await queued.result(timeout=5, poll_delay=0.05)
        finally:
            await worker.close()
            await pool.aclose()

    return asyncio.run(run())


def test_example_job_runs_and_finishes() -> None:
    assert run_job(job(ping)) == "pong"


def test_a_job_that_fails_once_is_tried_again() -> None:
    tries = 0

    async def fails_once(ctx: dict[str, Any]) -> str:
        nonlocal tries
        tries += 1
        if tries == 1:
            raise ConnectionError
        return "done"

    assert run_job(job(fails_once, retry_delay=0.01)) == "done"
    assert tries == 2


def test_a_job_that_keeps_failing_stops_after_three_tries() -> None:
    tries = 0

    async def always_fails(ctx: dict[str, Any]) -> None:
        nonlocal tries
        tries += 1
        raise ConnectionError("still down")

    with pytest.raises(ConnectionError, match="still down"):
        run_job(job(always_fails, retry_delay=0.01))
    assert tries == 3


def test_a_job_that_hangs_is_stopped_and_tried_again() -> None:
    tries = 0

    async def hangs(ctx: dict[str, Any]) -> None:
        nonlocal tries
        tries += 1
        await asyncio.sleep(30)

    with pytest.raises(TimeoutError):
        run_job(job(hangs, timeout=0.05, retry_delay=0.01))
    assert tries == 3


def test_job_logs_show_failures_but_not_arguments_or_messages(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logs()

    async def send_email(ctx: dict[str, Any], address: str) -> None:
        raise ValueError(f"cannot send to {address}")

    with pytest.raises(ValueError, match="cannot send"):
        run_job(job(send_email, retry_delay=0.01), EMAIL)

    output = capsys.readouterr()
    assert EMAIL not in output.out + output.err
    entries = [json.loads(line) for line in output.out.splitlines()]
    failures = [entry for entry in entries if entry["level"] == "error"]
    assert len(failures) == 1
    assert failures[0]["job"] == "send_email"
    assert failures[0]["job_id"]
    assert failures[0]["exception"]["type"] == "ValueError"
