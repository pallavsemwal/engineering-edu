"""How background jobs run: retries, logs and the worker itself."""

import asyncio
import functools
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import structlog
from arq.connections import RedisSettings
from arq.worker import Function, Retry, Worker, func

from app.core.config import settings

MAX_TRIES = 3
TIMEOUT_SECONDS = 60
DEFAULT_QUEUE = "arq:queue"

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


def create_worker(
    functions: Sequence[Function], *, queue_name: str = DEFAULT_QUEUE, burst: bool = False
) -> Worker:
    """Create a worker. With burst, it stops once the queue is empty."""
    return Worker(
        functions,
        queue_name=queue_name,
        burst=burst,
        redis_settings=RedisSettings.from_dsn(settings.redis_url),
    )
