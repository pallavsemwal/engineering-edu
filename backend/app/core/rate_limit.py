from fastapi import HTTPException, Request, status
from redis.asyncio import Redis

WINDOW_SECONDS = 60


async def limit_per_address(request: Request, *, action: str, per_minute: int) -> None:
    """Refuse the request if this address has done this action too often in the last minute."""
    redis: Redis = request.app.state.redis
    address = request.client.host if request.client else "unknown"
    key = f"rate:{action}:{address}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.set(key, 0, ex=WINDOW_SECONDS, nx=True)
        pipe.incr(key)
        pipe.ttl(key)
        _, count, seconds_left = await pipe.execute()
    if count > per_minute:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many attempts. Please wait a minute and try again.",
            headers={"Retry-After": str(max(seconds_left, 1))},
        )
