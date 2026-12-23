"""Keep ready-made answers in Redis. Only for public data that is the same for everyone."""

import json
import uuid
from collections.abc import Callable
from typing import Annotated, Any

import structlog
from anyio import from_thread
from arq import ArqRedis
from fastapi import Depends, Request
from redis.exceptions import RedisError

from app.core.config import settings

# If a "forget" is ever lost, an old answer lives at most this long.
MAX_AGE_SECONDS = 300

logger = structlog.get_logger(__name__)


class Cache:
    """Use from ordinary (not async) endpoints. If Redis is down, everything still works, slower."""

    def __init__(self, redis: ArqRedis) -> None:
        self._redis = redis

    def get_or_make[T](self, group: str, key: str, make: Callable[[], T]) -> T:
        """The cached answer, or a new one. Empty answers aren't cached, so that nobody can
        fill Redis by asking for things that don't exist."""

        async def read() -> tuple[str, Any]:
            edition = await self._redis.get(_edition(group))
            place = f"{settings.cache_prefix}:{group}:{(edition or b'').decode()}:{key}"
            return place, await self._redis.get(place)

        try:
            # Where to save is decided before reading the database. If the content changes in
            # between, the old answer lands in the old edition, where nobody looks.
            place, cached = from_thread.run(read)
        except RedisError as error:
            logger.warning("cache unavailable", error=type(error).__name__)
            return make()
        if cached is not None:
            saved: T = json.loads(cached)
            return saved
        made = make()
        if made:
            self._try(lambda: self._redis.set(place, json.dumps(made), ex=MAX_AGE_SECONDS))
        return made

    def forget(self, group: str) -> None:
        """Start a new edition. Call after the change is committed."""
        self._try(lambda: self._redis.set(_edition(group), uuid.uuid4().hex))

    def _try(self, action: Callable[[], Any]) -> None:
        async def run() -> None:
            await action()

        try:
            from_thread.run(run)
        except RedisError as error:
            logger.warning("cache unavailable", error=type(error).__name__)


def _edition(group: str) -> str:
    return f"{settings.cache_prefix}:{group}:edition"


def get_cache(request: Request) -> Cache:
    return Cache(request.app.state.redis)


CacheDep = Annotated[Cache, Depends(get_cache)]
