import asyncio

from redis.asyncio import Redis
from sqlalchemy import Engine, text


class HealthRepository:
    """Asks each service for the smallest possible reply."""

    def __init__(self, engine: Engine, redis: Redis) -> None:
        self._engine = engine
        self._redis = redis

    async def ping_postgres(self) -> None:
        await asyncio.to_thread(self._select_one)

    async def ping_redis(self) -> None:
        await self._redis.ping()

    def _select_one(self) -> None:
        with self._engine.connect() as connection:
            connection.execute(text("SELECT 1"))
