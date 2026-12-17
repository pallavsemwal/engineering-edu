import asyncio
from collections.abc import Awaitable
from typing import Literal

import structlog
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.repositories.health import HealthRepository

CHECK_TIMEOUT_SECONDS = 2

CheckResult = Literal["ok", "failed"]

logger = structlog.get_logger(__name__)


async def check_services(repository: HealthRepository) -> dict[str, CheckResult]:
    """Check every service at the same time, so a slow one can't delay the others."""
    postgres, redis = await asyncio.gather(
        _check("postgres", repository.ping_postgres()),
        _check("redis", repository.ping_redis()),
    )
    return {"postgres": postgres, "redis": redis}


async def _check(name: str, ping: Awaitable[None]) -> CheckResult:
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
            await ping
    except (SQLAlchemyError, RedisError, OSError) as error:  # TimeoutError is an OSError
        # Only the type: the message can contain connection details.
        logger.warning("readiness check failed", service=name, error=type(error).__name__)
        return "failed"
    return "ok"
