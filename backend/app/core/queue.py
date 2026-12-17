from typing import Annotated

from anyio import from_thread
from arq import ArqRedis
from fastapi import Depends, Request

from app.core.config import settings


class JobQueue:
    """Hand work to the background worker. Use from ordinary (not async) endpoints."""

    def __init__(self, redis: ArqRedis) -> None:
        self._redis = redis

    def add(self, job: str, *args: str) -> None:
        """Arguments wait in Redis, so pass IDs, never personal data."""

        async def enqueue() -> None:
            await self._redis.enqueue_job(job, *args, _queue_name=settings.job_queue)

        from_thread.run(enqueue)


def get_queue(request: Request) -> JobQueue:
    return JobQueue(request.app.state.redis)


QueueDep = Annotated[JobQueue, Depends(get_queue)]
