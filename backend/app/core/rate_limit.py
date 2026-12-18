from fastapi import HTTPException, Request, status
from redis.asyncio import Redis

MINUTE = 60
DAY = 24 * 60 * 60


async def seconds_to_wait(redis: Redis, key: str, *, limit: int, window: int) -> int:
    """Count one use. Returns 0 if it's within the limit, or how long to wait if it isn't."""
    key = f"rate:{key}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.set(key, 0, ex=window, nx=True)
        pipe.incr(key)
        pipe.ttl(key)
        _, count, seconds_left = await pipe.execute()
    return max(int(seconds_left), 1) if count > limit else 0


async def limit_per_address(request: Request, *, action: str, per_minute: int) -> None:
    """Refuse the request if this address has done this action too often in the last minute."""
    address = request.client.host if request.client else "unknown"
    wait = await seconds_to_wait(
        request.app.state.redis, f"{action}:{address}", limit=per_minute, window=MINUTE
    )
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many attempts. Please wait a minute and try again.",
            headers={"Retry-After": str(wait)},
        )
