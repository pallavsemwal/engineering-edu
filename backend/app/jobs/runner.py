"""How background jobs run: retries, logs and the worker itself."""

import asyncio
import functools
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import structlog
from arq.connections import RedisSettings
from arq.cron import CronJob, cron
from arq.worker import Function, Retry, Worker, func
from sqlalchemy import create_engine

from app.core.config import settings

MAX_TRIES = 3
TIMEOUT_SECONDS = 60

Job = Callable[..., Awaitable[Any]]

logger = structlog.get_logger(__name__)


def job(function: Job, *, timeout: float = TIMEOUT_SECONDS, retry_delay: float = 5) -> Function:
    """Make a function a job: up to 3 tries, waiting longer each time, logged without arguments.

    A job can run more than once, so running it again must be safe.
    """

    @functools.wraps(function)
    async def run(ctx: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        attempt = ctx["job_try"]
        with structlog.contextvars.bound_contextvars(
            job=function.__name__, job_id=ctx["job_id"], attempt=attempt
        ):
            try:
                async with asyncio.timeout(timeout):
                    result = await function(ctx, *args, **kwargs)
            except Exception as error:
                if attempt < MAX_TRIES:
                    logger.warning("job will be retried", error=type(error).__name__)
                    raise Retry(defer=retry_delay * 2 ** (attempt - 1)) from error
                logger.exception("job failed")
                raise
            logger.info("job finished")
            return result

    # arq's own limit is a backstop. Ours comes first, so timeouts are retried and logged too.
    return func(run, name=function.__name__, max_tries=MAX_TRIES, timeout=timeout + 10)


def every_hour(function: Job) -> CronJob:
    """Run a job at the start of every hour. Only one worker runs it, however many there are."""
    scheduled = job(function)
    return cron(
        scheduled.coroutine,
        name=scheduled.name,
        minute=0,
        max_tries=MAX_TRIES,
        timeout=scheduled.timeout_s,
    )


async def _open_database(ctx: dict[str, Any]) -> None:
    ctx["engine"] = create_engine(settings.database_url, pool_pre_ping=True)


async def _close_database(ctx: dict[str, Any]) -> None:
    ctx["engine"].dispose()


def create_worker(
    functions: Sequence[Function],
    *,
    scheduled: Sequence[CronJob] = (),
    queue_name: str | None = None,
    burst: bool = False,
) -> Worker:
    """Create a worker. With burst, it stops once the queue is empty."""
    return Worker(
        functions,
        cron_jobs=scheduled,
        queue_name=queue_name or settings.job_queue,
        burst=burst,
        on_startup=_open_database,
        on_shutdown=_close_database,
        redis_settings=RedisSettings.from_dsn(settings.redis_url),
    )
